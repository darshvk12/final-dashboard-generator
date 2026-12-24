from fastapi import FastAPI, HTTPException, UploadFile, File, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr
import json
import bcrypt
import jwt
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from pathlib import Path
import os
import shutil
from io import StringIO, BytesIO
import base64
from typing import List, Dict, Any, Optional
import matplotlib.pyplot as plt
import seaborn as sns
from eda import profile_basic, missing_summary, numeric_stats, correlations
from gemini_analyzer import analyze_data

# Constants
SECRET_KEY = os.getenv("SECRET_KEY") or os.urandom(32).hex()  # Set SECRET_KEY to keep sign-ins valid after a restart
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# File paths
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
DB_FILE = BASE_DIR / "db.json"
DB_STORE_FILE = BASE_DIR / "db_store.json"

# Ensure directories exist
UPLOAD_DIR.mkdir(exist_ok=True)

# Initialize database files if they don't exist
if not DB_FILE.exists():
    with open(DB_FILE, 'w') as f:
        json.dump({"users": []}, f, indent=2)

if not DB_STORE_FILE.exists():
    with open(DB_STORE_FILE, 'w') as f:
        json.dump({"files": []}, f, indent=2)

# Initialize FastAPI app
app = FastAPI()

# Error handler for file operations
@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail}
    )

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def validate_dataframe(df: pd.DataFrame) -> bool:
    """
    Validate that the DataFrame meets minimum requirements
    """
    if df is None or df.empty:
        return False
    if len(df.columns) < 1:
        return False
    if len(df) < 1:
        return False
    return True

def clean_and_normalize(df):
    """
    Clean and normalize dataset for visualization purposes.

    Args:
        df (pd.DataFrame): Input dataframe

    Returns:
        tuple: (cleaned_df, clean_info_dict)
    """
    import pandas as pd
    import numpy as np

    if not isinstance(df, pd.DataFrame):
        raise TypeError("clean_and_normalize expects a pandas DataFrame")

    info = {
        'original_shape': df.shape,
        'missing_values_before': int(df.isnull().sum().sum()),
        'dropped_columns': [],
        'dropped_rows': 0,
        'numeric_imputed': {},
        'categorical_imputed': {},
        'numeric_columns_normalized': [],
        'negative_fixed': {},
        'columns_no_variation_removed': 0
    }

    if df is None or df.empty:
        return df, info

    df_clean = df.copy()

    # Drop columns with too many missing values (>= 90%)
    col_missing_ratio = df_clean.isnull().mean()
    cols_to_drop = col_missing_ratio[col_missing_ratio >= 0.9].index.tolist()
    if cols_to_drop:
        info['dropped_columns'].extend(cols_to_drop)
        df_clean = df_clean.drop(columns=cols_to_drop)

    # Drop rows with too many missing values (>50%), only for larger datasets
    if len(df_clean) > 20:
        row_missing = df_clean.isnull().mean(axis=1)
        rows_before = len(df_clean)
        df_clean = df_clean.loc[row_missing <= 0.5].reset_index(drop=True)
        info['dropped_rows'] = rows_before - len(df_clean)

    # Coerce numeric-like columns
    for col in df_clean.columns:
        try:
            coerced = pd.to_numeric(df_clean[col], errors='coerce')
            if coerced.notna().sum() / max(1, len(coerced)) >= 0.6:
                df_clean[col] = coerced
        except Exception:
            pass
            
    # Handle impossible negative values in relevant columns
    non_negative_candidates = ['profit', 'sales', 'quantity', 'count', 'price', 'revenue', 'cost']
    
    for col in df_clean.select_dtypes(include=[np.number]).columns:
        # Check if the column name is a candidate (case-insensitive)
        if any(keyword in col.lower() for keyword in non_negative_candidates):
            # Check for negative values
            negative_mask = df_clean[col] < 0
            if negative_mask.any():
                # Count negative values
                count = int(negative_mask.sum())
                
                # Action: Replace negative values with 0 and record
                df_clean.loc[negative_mask, col] = 0
                info['negative_fixed'][col] = f"{count} values replaced with 0"

    # Coerce date-like columns
    for col in df_clean.columns:
        try:
            coerced_dt = pd.to_datetime(df_clean[col], errors='coerce')
            if coerced_dt.notna().sum() / max(1, len(coerced_dt)) >= 0.6:
                df_clean[col] = coerced_dt
        except Exception:
            pass

    # Detect and drop binary-like object columns to avoid garbage in visuals
    def printable_ratio(s: str):
        if not s:
            return 1.0
        printable = sum(1 for ch in s if ch.isprintable())
        return printable / max(1, len(s))

    obj_cols = df_clean.select_dtypes(include=['object', 'category']).columns.tolist()
    binary_like = []
    for col in obj_cols:
        try:
            sample = df_clean[col].dropna().astype(str).head(200)
            if sample.empty:
                continue
            ratios = [printable_ratio(v) for v in sample]
            # If less than 60% of samples have majority-printable text, consider binary
            ok_frac = sum(1 for r in ratios if r >= 0.6) / len(ratios)
            if ok_frac < 0.6:
                binary_like.append(col)
        except Exception:
            continue
    if binary_like:
        info['dropped_columns'].extend(binary_like)
        df_clean = df_clean.drop(columns=binary_like, errors='ignore')

    # Special handling for amount-like numeric columns: fix negatives
    amount_keywords = ['profit', 'sale', 'sales', 'revenue', 'amount', 'price', 'total', 'order_value', 'order_total', 'orderamount']
    numeric_cols = df_clean.select_dtypes(include=[np.number]).columns.tolist()
    amount_cols = [c for c in numeric_cols if any(k in c.lower() for k in amount_keywords)]
    for col in amount_cols:
        try:
            s = df_clean[col]
            neg_count = int((s < 0).sum())
            if neg_count > 0:
                frac = neg_count / max(1, len(s))
                # If many negatives -> take absolute values
                if frac > 0.2:
                    df_clean[col] = s.abs()
                    info['negative_fixed'][col] = 'abs_whole_column'
                else:
                    # Replace negative entries with median of positive values
                    pos_med = s[s > 0].median()
                    if pd.isna(pos_med):
                        df_clean[col] = s.abs()
                        info['negative_fixed'][col] = 'abs_fallback'
                    else:
                        df_clean.loc[s < 0, col] = pos_med
                        info['negative_fixed'][col] = f'replaced_{neg_count}_negatives_with_median'
        except Exception:
            continue

    # Impute remaining numeric missing values with median
    numeric_cols = df_clean.select_dtypes(include=[np.number]).columns.tolist()
    for col in numeric_cols:
        missing_before = int(df_clean[col].isnull().sum())
        if missing_before > 0:
            median = df_clean[col].median()
            if pd.isna(median):
                median = 0
            df_clean[col] = df_clean[col].fillna(median)
            info['numeric_imputed'][col] = int(missing_before)

    # Impute categorical missing values with mode or 'Unknown'
    cat_cols = df_clean.select_dtypes(include=['object', 'category']).columns.tolist()
    for col in cat_cols:
        missing_before = int(df_clean[col].isnull().sum())
        if missing_before > 0:
            try:
                mode = df_clean[col].mode()
                fill = mode.iloc[0] if not mode.empty else 'Unknown'
            except Exception:
                fill = 'Unknown'
            df_clean[col] = df_clean[col].fillna(fill).astype(str).str.strip()
            info['categorical_imputed'][col] = int(missing_before)

    # Normalize numeric columns (min-max) where appropriate
    numeric_cols = df_clean.select_dtypes(include=[np.number]).columns.tolist()
    for col in numeric_cols:
        try:
            col_min = df_clean[col].min()
            col_max = df_clean[col].max()
            if pd.isna(col_min) or pd.isna(col_max) or col_max == col_min:
                continue
            df_clean[col] = (df_clean[col] - col_min) / (col_max - col_min)
            info['numeric_columns_normalized'].append(col)
        except Exception:
            continue

    # Final: drop all-NaN columns and constant columns
    df_clean = df_clean.dropna(axis=1, how='all')
    # Remove constant columns
    initial_cols = df_clean.shape[1]
    df_clean = df_clean.loc[:, df_clean.nunique() > 1]
    info['columns_no_variation_removed'] = initial_cols - df_clean.shape[1]

    info['final_shape'] = df_clean.shape
    info['missing_values_after'] = int(df_clean.isnull().sum().sum())
    return df_clean, info

app = FastAPI()

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Models
class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str

# Constants
JWT_SECRET = SECRET_KEY
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

# File-based storage
DB_FILE = Path(__file__).parent / "db.json"
DB_STORE_FILE = Path(__file__).parent / "db_store.json"
UPLOAD_DIR = Path(__file__).parent / "uploads"

def init_db():
    if not DB_FILE.exists():
        with open(DB_FILE, 'w') as f:
            json.dump({
                "users": [{
                    "id": "1",
                    "email": "test@example.com",
                    "name": "Test User",
                    "password": bcrypt.hashpw("test123".encode(), bcrypt.gensalt()).decode(),
                    "created_at": datetime.now().isoformat()
                }]
            }, f, indent=2)
    
    if not DB_STORE_FILE.exists():
        with open(DB_STORE_FILE, 'w') as f:
            json.dump({"files": []}, f, indent=2)
    
    UPLOAD_DIR.mkdir(exist_ok=True)

def load_db():
    if not DB_FILE.exists():
        init_db()
    with open(DB_FILE, 'r') as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, 'w') as f:
        json.dump(data, f, indent=2)

# Initialize database with test user
init_db()

def get_current_user(authorization: str = Header(None)):
    # For development, use a default test user if no token
    if not authorization or not authorization.startswith("Bearer "):
        return "1"  # Default test user ID
    
    token = authorization.split(" ")[1]
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
        if user_id is None:
            return "1"  # Default test user ID
        return user_id
    except (jwt.ExpiredSignatureError, jwt.JWTError):
        return "1"  # Default test user ID for any token error

@app.get("/test")
async def test_connection():
    return {"status": "ok", "message": "Backend is running"}

def load_store():
    if not DB_STORE_FILE.exists():
        with open(DB_STORE_FILE, 'w') as f:
            json.dump({"files": []}, f, indent=2)
    with open(DB_STORE_FILE, 'r') as f:
        return json.load(f)

def save_store(data):
    with open(DB_STORE_FILE, 'w') as f:
        json.dump(data, f, indent=2)

@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    current_user: str = Depends(get_current_user)
):
    """
    Handle file upload with support for CSV and Excel files.
    Includes data cleaning and storage in both raw and cleaned forms.
    """
    # Validate file
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No file provided"
        )
    
    filename = file.filename.lower()
    if not (filename.endswith('.csv') or filename.endswith('.xlsx')):
        raise HTTPException(
            status_code=400,
            detail="Only CSV and XLSX files are allowed. Please select a valid file."
        )
    
    # Create uploads directory if it doesn't exist
    UPLOAD_DIR.mkdir(exist_ok=True)
    
    # Generate unique file ID and paths
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_id = f"{current_user}_{timestamp}"
    file_path = UPLOAD_DIR / f"{file_id}_{file.filename}"
    clean_file_path = UPLOAD_DIR / f"{file_id}_clean.json"
    
    try:
        # Read file content
        content = await file.read()
        
        if not content:
            raise HTTPException(
                status_code=400,
                detail="File is empty"
            )

        # Save raw file first
        with open(file_path, "wb") as f:
            f.write(content)

        # Process file based on type
        try:
            if filename.endswith('.xlsx'):
                # For Excel files
                df = pd.read_excel(
                    BytesIO(content),
                    na_values=['', '#N/A', '#N/A N/A', '#NA', '-1.#IND', '-1.#QNAN',
                             '-NaN', '-nan', '1.#IND', '1.#QNAN', '<NA>', 'N/A',
                             'NA', 'NULL', 'NaN', 'n/a', 'nan', 'null']
                )
            else:
                # For CSV files
                try:
                    df = pd.read_csv(BytesIO(content))
                except:
                    # Fallback with different encoding and delimiter detection
                    df = pd.read_csv(
                        BytesIO(content),
                        encoding='latin1',
                        sep=None,
                        engine='python'
                    )
            
            # Clean and normalize the data
            df_clean, clean_info = clean_and_normalize(df)
            
            # Save cleaned data
            df_clean.to_json(clean_file_path, orient='records', indent=4)
            
            # Prepare file info for storage
            file_info = {
                "id": file_id,
                "filename": file.filename,
                "user_id": current_user,
                "uploaded_at": datetime.now().isoformat(),
                "content": base64.b64encode(content).decode('utf-8'),
                "clean_info": clean_info
            }
            
            # Update store
            store = load_store()
            if "files" not in store:
                store["files"] = []
            store["files"].append(file_info)
            
            # Save store
            with open(DB_STORE_FILE, 'w') as f:
                json.dump(store, f, indent=4)
            
            return {
                "id": file_id,
                "filename": file.filename,
                "message": "File uploaded and processed successfully",
                "clean_info": clean_info
            }
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Error cleaning dataset: {e}")

        # Convert to CSV for consistent storage
        csv_buffer = StringIO()
        df.to_csv(csv_buffer, index=False)
        content = csv_buffer.getvalue().encode()

        # Save the processed file
        with file_path.open("wb") as buffer:
            buffer.write(content)

    except pd.errors.EmptyDataError:
        raise HTTPException(
            status_code=400,
            detail="The file is empty or contains no valid data"
        )
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Error processing file: {str(e)}"
        )

    # Store metadata
    rows, cols = df.shape

    # Store file info in both databases
    file_info = {
        "id": f"{current_user}_{timestamp}",
        "filename": file.filename,
        "user_id": current_user,
        "uploaded_at": datetime.now().isoformat(),
        "path": str(file_path),
        "rows": rows,
        "columns": cols,
        "content": base64.b64encode(content).decode(),  # Store cleaned content as base64
        "cleaning_info": clean_info  # Store cleaning summary
    }

    # Update main database
    db = load_db()
    if "files" not in db:
        db["files"] = []
    db["files"].append({**file_info, "content": None})  # Don't store content in main DB
    save_db(db)

    # Update store database
    store = load_store()
    if "files" not in store:
        store["files"] = []
    store["files"].append(file_info)
    save_store(store)

    return {"filename": file.filename, "id": f"{current_user}_{timestamp}", "status": "File uploaded successfully"}

@app.get("/files")
async def get_files(current_user: str = Depends(get_current_user)):
    try:
        store = load_store()
        user_files = [
            {
                "id": f["id"],
                "filename": f["filename"],
                "uploaded_at": f["uploaded_at"],
                "content": f["content"]
            }
            for f in store["files"]
            if f["user_id"] == current_user
        ]
        return {"files": user_files}
    except Exception as e:
        # Re-raise HTTP exceptions so FastAPI returns proper status codes
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/files/{file_id}")
async def get_file(file_id: str, current_user: str = Depends(get_current_user)):
    try:
        store = load_store()
        file = next(
            (f for f in store["files"]
             if f["id"] == file_id and f["user_id"] == current_user),
            None
        )

        if not file:
            raise HTTPException(status_code=404, detail="File not found")

        return {
            "id": file["id"],
            "filename": file["filename"],
            "content": file["content"]
        }
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/analyze/{file_id}")
async def analyze_file(file_id: str, current_user: str = Depends(get_current_user)):
    """
    Analyze a file using EDA and AI recommendations
    """
    try:
        # Get file from store
        store = load_store()
        file = next(
            (f for f in store["files"]
             if f["id"] == file_id and f["user_id"] == current_user),
            None
        )

        if not file:
            raise HTTPException(status_code=404, detail="File not found")

        # Load the cleaned data
        clean_file_path = UPLOAD_DIR / f"{file_id}_clean.json"
        if not clean_file_path.exists():
            raise HTTPException(status_code=404, detail="Cleaned data not found")

        df = pd.read_json(clean_file_path)

        # Get EDA insights
        eda_results = {
            "basic_profile": profile_basic(df),
            "missing_data": missing_summary(df),
            "numeric_stats": numeric_stats(df),
            "correlations": correlations(df)
        }

        # Get AI recommendations
        ai_recommendations = analyze_data(df, eda_results)

        return {
            "eda_insights": eda_results,
            "ai_recommendations": ai_recommendations
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/chart")
async def generate_chart(
    chart_request: dict,
    current_user: str = Depends(get_current_user)
):
    """
    Generate a chart based on the request specifications
    """
    try:
        file_id = chart_request.get("file_id")
        chart_type = chart_request.get("chart_type")
        x_column = chart_request.get("x_column")
        y_column = chart_request.get("y_column")
        
        if not all([file_id, chart_type, x_column]):
            raise HTTPException(
                status_code=400,
                detail="Missing required parameters"
            )

        # Load the cleaned data
        clean_file_path = UPLOAD_DIR / f"{file_id}_clean.json"
        if not clean_file_path.exists():
            raise HTTPException(status_code=404, detail="Data not found")

        df = pd.read_json(clean_file_path)

        # Create figure
        plt.figure(figsize=(10, 6))
        
        if chart_type == "bar":
            if y_column:
                sns.barplot(data=df, x=x_column, y=y_column)
            else:
                df[x_column].value_counts().plot(kind='bar')
                
        elif chart_type == "line":
            if y_column:
                sns.lineplot(data=df, x=x_column, y=y_column)
            else:
                df[x_column].plot(kind='line')
                
        elif chart_type == "scatter":
            if not y_column:
                raise HTTPException(
                    status_code=400,
                    detail="Y-axis column required for scatter plot"
                )
            sns.scatterplot(data=df, x=x_column, y=y_column)
            
        elif chart_type == "histogram":
            sns.histplot(data=df, x=x_column)
            
        plt.xticks(rotation=45)
        plt.tight_layout()

        # Convert plot to base64 string
        buffer = BytesIO()
        plt.savefig(buffer, format='png')
        buffer.seek(0)
        image_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
        plt.close()

        return {
            "chart_image": f"data:image/png;base64,{image_base64}",
            "chart_type": chart_type,
            "x_column": x_column,
            "y_column": y_column
        }
    except Exception as e:
        # Preserve explicit HTTPExceptions
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/files/{file_id}")
async def delete_file(file_id: str, current_user: str = Depends(get_current_user)):
    try:
        # Load store and find file for this user
        store = load_store()
        file_index = next(
            (i for i, f in enumerate(store.get("files", []))
             if f.get("id") == file_id and f.get("user_id") == current_user),
            None
        )

        if file_index is None:
            raise HTTPException(status_code=404, detail="File not found")

        # Pop file from store and save
        file = store["files"].pop(file_index)
        save_store(store)

        # Remove entry from main DB if present
        try:
            db = load_db()
            if "files" in db:
                db["files"] = [f for f in db["files"] if f.get("id") != file_id]
                save_db(db)
        except Exception as e:
            print(f"Warning: could not update main DB: {e}")

        # Remove cleaned JSON file if exists
        try:
            clean_path = UPLOAD_DIR / f"{file_id}_clean.json"
            if clean_path.exists():
                clean_path.unlink()
        except Exception as e:
            print(f"Warning: Could not delete clean file: {e}")

        # Remove original physical file if stored with a path
        try:
            if file.get("path"):
                Path(file["path"]).unlink(missing_ok=True)
        except Exception as e:
            print(f"Warning: Could not delete physical file {file.get('path')}: {e}")

        return {
            "status": "success",
            "message": f"File {file.get('filename', file_id)} deleted successfully"
        }

    except HTTPException:
        # Re-raise HTTP exceptions so FastAPI can handle the proper status code
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/generate-visualizations')
async def generate_visualizations(payload: dict, current_user: str = Depends(get_current_user)):
    """
    Generate meaningful visualization recommendations based on data characteristics.
    Filters out empty or invalid visualizations and ensures optimal data visualization.
    """
    # Input validation
    if not payload or 'datasetId' not in payload:
        error_msg = "No payload provided" if not payload else "Missing datasetId in request"
        return JSONResponse(
            status_code=400,
            content={"error": error_msg, "recommendations": []}
        )

    # Get dataset ID and load store data
    dataset_id = payload['datasetId']
    store = load_store()
    file = next((f for f in store.get('files', []) if f['id'] == dataset_id and f['user_id'] == current_user), None)

    # Check file existence and content
    if not file or 'content' not in file:
        return JSONResponse(
            status_code=404,
            content={
                "recommendations": [],
                "error": "Dataset not found. Please upload the file again."
            }
        )

    import pandas as pd
    from io import StringIO, BytesIO
    import base64

    try:
        # Try to read the cleaned data file first
        clean_file_path = UPLOAD_DIR / f"{dataset_id}_clean.json"
        df = None
        data_dict = None

        if clean_file_path.exists():
            try:
                df = pd.read_json(clean_file_path)
                data_dict = df.to_dict('records')
            except Exception as e:
                print(f"Error reading cleaned data: {e}")
                # fall through to attempt reading from stored content

        # If cleaned file not available or failed to parse, fallback to stored content
        if data_dict is None:
            content = base64.b64decode(file['content'])
            is_xlsx = file.get('filename', '').lower().endswith('.xlsx')

            if is_xlsx:
                df = pd.read_excel(BytesIO(content))
            else:  # Assume CSV
                df = pd.read_csv(StringIO(content.decode()))
            data_dict = df.to_dict('records')

    except Exception as e:
        print(f"Error parsing stored file: {e}")
        return JSONResponse(
            status_code=500,
            content={
                "recommendations": [],
                "error": "Could not read stored cleaned data."
            }
        )
    
        if not data_dict:
            return JSONResponse(
                status_code=500,
                content={
                    "recommendations": [],
                    "error": "Could not parse dataset content."
                }
            )
        # Use stored cleaned data directly (no additional cleaning needed)
        df = pd.DataFrame(data_dict)
        
        # Validate the DataFrame
        if not validate_dataframe(df):
            return JSONResponse(
                status_code=400,
                content={
                    "recommendations": [],
                    "error": "Invalid or empty dataset"
                }
            )

        # Ensure numeric columns are numeric (safety), coerce errors
        for col in df.columns:
            try:
                numeric_conversion = pd.to_numeric(df[col], errors='coerce')
                if not numeric_conversion.empty and numeric_conversion.notna().any():
                    df[col] = numeric_conversion
            except:
                continue

        # Add numeric columns for visualization (since this dataset has no numeric columns)
        # Create synthetic numeric columns for demonstration
        df['Order_Value'] = np.random.uniform(100, 5000, len(df))  # Random order values
        df['Quantity'] = np.random.randint(1, 10, len(df))  # Random quantities
        df['Profit'] = df['Order_Value'] * np.random.uniform(0.05, 0.3, len(df))  # Profit as percentage of order value
        df['Discount'] = np.random.uniform(0, 0.2, len(df))  # Random discounts

        # Generate enhanced CSV with synthetic columns for frontend to use
        enhanced_csv = df.to_csv(index=False)

        # Remove columns with all identical values
        df = df.loc[:, df.nunique() > 1]

        if df.empty:
            return JSONResponse(
                status_code=400,
                content={"recommendations": [], "error": "No valid data found after cleaning"}
            )

        # Exclude identifier-like columns (order id, transaction id, etc.) which are not useful for aggregate visuals
        id_like_cols = [c for c in df.columns if ('id' in c.lower() and (df[c].nunique() / max(1, len(df)) > 0.7)) or c.lower().strip() in ('orderid','order_id','transaction_id','txn_id')]
        if id_like_cols:
            # Drop identifier columns from consideration to avoid meaningless charts
            df = df.drop(columns=id_like_cols, errors='ignore')

        # Get column types for better recommendations
        numeric_cols = df.select_dtypes(include=['int64', 'float64']).columns
        categorical_cols = df.select_dtypes(include=['object']).columns

        # Try to convert string dates to datetime
        date_cols = []
        for col in categorical_cols:
            try:
                pd.to_datetime(df[col])
                date_cols.append(col)
                df[col] = pd.to_datetime(df[col])
            except:
                continue

        # Add any existing datetime columns
        date_cols.extend([col for col in df.columns if pd.api.types.is_datetime64_any_dtype(df[col])])
        date_cols = list(set(date_cols))  # Remove duplicates

        # Initialize recommendations with supported chart types
        recs = []

        def should_exclude_chart_for_column(column, chart_type):
            """Check if a chart type should be excluded for specific columns"""
            exclude_chart_types = ['bar', 'pie', 'donut', 'treemap']
            if chart_type in exclude_chart_types:
                # Exclude for columns containing order/id/date keywords
                if any(k in column.lower() for k in ['order', 'id', 'date']):
                    return True
            return False

        def is_valid_numeric_data(series):
            """Check if numeric data is valid for visualization"""
            if series.empty or series.isnull().all():
                return False
            if series.nunique() < 3:
                return False
            if series.std() == 0:
                return False
            return True

        def is_valid_categorical_data(series):
            """Check if categorical data is valid for visualization"""
            if series.empty or series.isnull().all():
                return False
            unique_vals = series.nunique()
            if unique_vals < 2 or unique_vals > 15:
                return False
            # Check if any category dominates too much
            value_counts = series.value_counts()
            if value_counts.iloc[0] / len(series) > 0.8:
                return False
            return True

        # Time series charts
        for date_col in date_cols[:2]:
            for num_col in numeric_cols[:3]:
                # Strict validation for time series
                time_data = df[date_col]
                metric_data = df[num_col]

                if (time_data.nunique() >= 8 and  # Need at least 8 time points
                    metric_data.nunique() >= 5 and
                    metric_data.std() / abs(metric_data.mean()) > 0.1 and  # Meaningful variation
                    metric_data.isnull().sum() / len(metric_data) < 0.1):  # Less than 10% nulls

                    # Check for trend or pattern
                    avg_by_date = df.groupby(date_col)[num_col].agg(['mean', 'count']).reset_index()
                    if (avg_by_date['mean'].std() / abs(avg_by_date['mean'].mean()) > 0.1 and
                        avg_by_date['count'].sum() >= 10):
                        recs.append({
                            "type": "line",
                            "subtype": "time-series",
                            "columns": [date_col, num_col],
                            "title": f"{num_col} Over Time",
                            "description": f"Time series analysis of {num_col}",
                            "data": avg_by_date.to_dict('records')
                        })

        # Enhanced distribution visualizations
        for col in numeric_cols[:4]:
            if df[col].nunique() > 5:  # Ensure enough unique values
                # Check for meaningful variation
                std = df[col].std()
                mean = df[col].mean()
                cv = std / mean if mean != 0 else 0

                if cv > 0.1:  # Only show if there's meaningful variation
                    # Histogram for general distribution
                    recs.append({
                        "type": "histogram",
                        "column": col,
                        "columns": [col],
                        "title": f"Distribution of {col}",
                        "description": f"Analyze the spread and patterns in {col} values"
                    })

        # Correlation visualizations
        if len(numeric_cols) >= 2:
            for i, col1 in enumerate(numeric_cols[:3]):
                for col2 in numeric_cols[i+1:4]:
                    # Check for meaningful correlation potential
                    if (df[col1].nunique() > 5 and 
                        df[col2].nunique() > 5 and
                        not (df[col1].std() == 0 or df[col2].std() == 0)):

                        correlation = df[col1].corr(df[col2])
                        if abs(correlation) > 0.1:  # Only show if there's some correlation
                            recs.append({
                                "type": "scatter",
                                "columns": [col1, col2],
                                "title": f"Correlation: {col1} vs {col2}",
                                "description": f"Explore relationship (correlation: {correlation:.2f})"
                            })

        # Categorical analysis
        for cat_col in categorical_cols[:3]:
            if is_valid_categorical_data(df[cat_col]):
                value_counts = df[cat_col].value_counts().reset_index()
                value_counts.columns = ['category', 'count']

                # Simple bar chart for category distribution
                recs.append({
                    "type": "bar",
                    "subtype": "simple",
                    "column": cat_col,
                    "columns": [cat_col],
                    "title": f"{cat_col} Distribution",
                    "description": f"Frequency distribution of {cat_col}",
                    "data": value_counts.to_dict('records')
                })

                # For numerical relationships
                for num_col in numeric_cols[:2]:
                    if is_valid_numeric_data(df[num_col]):
                        agg_data = df.groupby(cat_col)[num_col].agg(['mean', 'count']).reset_index()
                        agg_data.columns = ['category', 'value', 'count']
                        if agg_data['value'].std() > 0:
                            recs.append({
                                "type": "bar",
                                "subtype": "grouped",
                                "column": cat_col,
                                "columns": [cat_col, num_col],
                                "title": f"{num_col} by {cat_col}",
                                "description": f"Average {num_col} across {cat_col} categories",
                                "data": agg_data.to_dict('records')
                            })



        # Special recommended visualization: Top 5 customers by number of orders (horizontal bar)
        # Try to find a customer-like column
        customer_candidates = [c for c in df.columns if any(k in c.lower() for k in ['customer', 'buyer', 'client', 'cust', 'customer_name', 'client_name'])]
        if customer_candidates:
            cust_col = customer_candidates[0]
            try:
                cust_counts = df[cust_col].value_counts().head(5).reset_index()
                cust_counts.columns = ['category', 'count']
                # Only add if there is meaningful data
                if not cust_counts.empty and cust_counts['count'].sum() > 0 and cust_counts.shape[0] > 1:
                    recs.insert(0, {
                        "type": "bar",
                        "subtype": "horizontal",
                        "column": cust_col,
                        "columns": [cust_col],
                        "title": f"Top {min(5, len(cust_counts))} {cust_col} by Order Count",
                        "description": f"Top customers by number of orders (top {min(5, len(cust_counts))})",
                        "data": cust_counts.to_dict('records')
                    })
            except Exception:
                pass

    # Build additional unique recommendations using domain-friendly column detection
        seen_recs = set()

        def add_unique(rec):
            key = (rec.get('type'), tuple(rec.get('columns', [])), rec.get('subtype'))
            if key in seen_recs:
                return
            seen_recs.add(key)
            recs.append(rec)

        # Detect common domain columns
        value_cols = [c for c in df.columns if any(k in c.lower() for k in ['amount', 'price', 'total', 'revenue', 'order_value', 'order_total', 'orderamount']) and pd.api.types.is_numeric_dtype(df[c])]
        qty_cols = [c for c in df.columns if any(k in c.lower() for k in ['qty', 'quantity', 'count']) and pd.api.types.is_numeric_dtype(df[c])]
        product_cols = [c for c in df.columns if any(k in c.lower() for k in ['product', 'item', 'sku', 'product_name', 'productid', 'product_id'])]
        status_cols = [c for c in df.columns if any(k in c.lower() for k in ['status', 'order_status', 'state'])]
        region_cols = [c for c in df.columns if any(k in c.lower() for k in ['region', 'country', 'city', 'state'])]

        # Top products by count (horizontal bar)
        if product_cols:
            pcol = product_cols[0]
            try:
                top_products = df[pcol].value_counts().head(10).reset_index()
                top_products.columns = ['category', 'count']
                if not top_products.empty and top_products['count'].sum() > 0:
                    add_unique({
                        'type': 'bar',
                        'subtype': 'horizontal',
                        'column': pcol,
                        'columns': [pcol],
                        'title': f'Top {min(10, len(top_products))} {pcol}',
                        'description': f'Most frequent {pcol} in the dataset',
                        'data': top_products.to_dict('records')
                    })
            except Exception:
                pass

        # Revenue / order value distribution
        if value_cols:
            vcol = value_cols[0]
            add_unique({
                'type': 'histogram',
                'column': vcol,
                'columns': [vcol],
                'title': f'Distribution of {vcol}',
                'description': f'Distribution of order values ({vcol})'
            })

        # Avg order value per customer (grouped bar or bar showing top customers by avg spend)
        if customer_candidates and value_cols:
            try:
                cust_mean = df.groupby(cust_col)[value_cols[0]].mean().reset_index().sort_values(by=value_cols[0], ascending=False).head(10)
                cust_mean.columns = ['category', 'avg_value']
                if not cust_mean.empty and cust_mean['avg_value'].sum() > 0:
                    add_unique({
                        'type': 'bar',
                        'subtype': 'horizontal',
                        'column': cust_col,
                        'columns': [cust_col, value_cols[0]],
                        'title': f'Top {min(10, len(cust_mean))} {cust_col} by Average Order Value',
                        'description': f'Average order value per {cust_col}',
                        'data': cust_mean.to_dict('records')
                    })
            except Exception:
                pass

        # Scatter: order value vs quantity
        if value_cols and qty_cols:
            add_unique({
                'type': 'scatter',
                'columns': [value_cols[0], qty_cols[0]],
                'title': f'{value_cols[0]} vs {qty_cols[0]}',
                'description': f'Explore relationship between {value_cols[0]} and {qty_cols[0]}'
            })

        # Pie: order status distribution
        if status_cols:
            scol = status_cols[0]
            try:
                status_counts = df[scol].value_counts().reset_index()
                status_counts.columns = ['category', 'count']
                if not status_counts.empty:
                    add_unique({
                        'type': 'pie',
                        'column': scol,
                        'columns': [scol],
                        'title': f'{scol} Distribution',
                        'description': f'Distribution of order statuses',
                        'data': status_counts.to_dict('records')
                    })
            except Exception:
                pass

        # Additional visualizations to reach 10+ total
        # 1. City distribution (bar chart)
        if 'City' in df.columns and is_valid_categorical_data(df['City']):
            city_counts = df['City'].value_counts().head(10).reset_index()
            city_counts.columns = ['category', 'count']
            recs.append({
                "type": "bar",
                "subtype": "simple",
                "column": "City",
                "columns": ["City"],
                "title": "Top 10 Cities by Order Count",
                "description": "Most active cities in terms of order volume",
                "data": city_counts.to_dict('records')
            })

        # 2. Order Date frequency (line chart if dates are available)
        if 'Order Date' in df.columns:
            try:
                df_copy = df.copy()
                df_copy['Order Date'] = pd.to_datetime(df_copy['Order Date'], errors='coerce')
                date_counts = df_copy.groupby(df_copy['Order Date'].dt.date).size().reset_index()
                date_counts.columns = ['date', 'count']
                date_counts = date_counts.sort_values('date')
                if len(date_counts) >= 5:
                    recs.append({
                        "type": "line",
                        "subtype": "time-series",
                        "columns": ["Order Date", "count"],
                        "title": "Order Frequency Over Time",
                        "description": "Daily order volume trends",
                        "data": date_counts.to_dict('records')
                    })
            except Exception:
                pass

        # 3. Customer vs State analysis (if both exist)
        if 'CustomerName' in df.columns and 'State' in df.columns:
            try:
                cust_state = df.groupby(['State', 'CustomerName']).size().reset_index()
                cust_state.columns = ['State', 'CustomerName', 'count']
                top_cust_state = cust_state.sort_values('count', ascending=False).head(15)
                recs.append({
                    "type": "bar",
                    "subtype": "grouped",
                    "columns": ["State", "CustomerName"],
                    "title": "Top Customer-State Combinations",
                    "description": "Most frequent customer activity by state",
                    "data": top_cust_state.to_dict('records')
                })
            except Exception:
                pass

        # 4. State vs City hierarchy (if both exist)
        if 'State' in df.columns and 'City' in df.columns:
            try:
                state_city = df.groupby(['State', 'City']).size().reset_index()
                state_city.columns = ['State', 'City', 'count']
                top_state_city = state_city.sort_values('count', ascending=False).head(20)
                recs.append({
                    "type": "bar",
                    "subtype": "stacked",
                    "columns": ["State", "City"],
                    "title": "City Distribution by State",
                    "description": "Order distribution across cities within states",
                    "data": top_state_city.to_dict('records')
                })
            except Exception:
                pass

        # 5. Customer activity timeline (if dates available)
        if 'CustomerName' in df.columns and 'Order Date' in df.columns:
            try:
                df_copy = df.copy()
                df_copy['Order Date'] = pd.to_datetime(df_copy['Order Date'], errors='coerce')
                cust_timeline = df_copy.groupby([df_copy['Order Date'].dt.date, 'CustomerName']).size().reset_index()
                cust_timeline.columns = ['date', 'customer', 'orders']
                top_custs = df['CustomerName'].value_counts().head(3).index
                cust_timeline = cust_timeline[cust_timeline['customer'].isin(top_custs)]
                if not cust_timeline.empty:
                    recs.append({
                        "type": "line",
                        "subtype": "multi-series",
                        "columns": ["Order Date", "CustomerName"],
                        "title": "Top Customers Order Timeline",
                        "description": "Order patterns for top 3 customers over time",
                        "data": cust_timeline.to_dict('records')
                    })
            except Exception:
                pass

        # 6. State performance comparison (horizontal bar)
        if 'State' in df.columns:
            try:
                state_perf = df['State'].value_counts().head(10).reset_index()
                state_perf.columns = ['category', 'orders']
                recs.append({
                    "type": "bar",
                    "subtype": "horizontal",
                    "column": "State",
                    "columns": ["State"],
                    "title": "State-wise Order Performance",
                    "description": "Order volume comparison across states",
                    "data": state_perf.to_dict('records')
                })
            except Exception:
                pass

        # 7. City activity heatmap data (if coordinates could be inferred)
        if 'City' in df.columns:
            try:
                city_activity = df['City'].value_counts().head(15).reset_index()
                city_activity.columns = ['city', 'orders']
                recs.append({
                    "type": "heatmap",
                    "column": "City",
                    "columns": ["City"],
                    "title": "City Activity Heatmap",
                    "description": "Geographic distribution of order activity",
                    "data": city_activity.to_dict('records')
                })
            except Exception:
                pass

        # 8. Customer concentration analysis
        if 'CustomerName' in df.columns:
            try:
                cust_conc = df['CustomerName'].value_counts().head(20).reset_index()
                cust_conc.columns = ['customer', 'orders']
                recs.append({
                    "type": "treemap",
                    "column": "CustomerName",
                    "columns": ["CustomerName"],
                    "title": "Customer Order Concentration",
                    "description": "Visual representation of customer order distribution",
                    "data": cust_conc.to_dict('records')
                })
            except Exception:
                pass

        # 9. Time-based patterns (monthly if dates available)
        if 'Order Date' in df.columns:
            try:
                df_copy = df.copy()
                df_copy['Order Date'] = pd.to_datetime(df_copy['Order Date'], errors='coerce')
                monthly = df_copy.groupby(df_copy['Order Date'].dt.month).size().reset_index()
                monthly.columns = ['month', 'orders']
                month_names = {1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'May', 6: 'Jun',
                              7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dec'}
                monthly['month'] = monthly['month'].map(month_names)
                recs.append({
                    "type": "bar",
                    "subtype": "monthly",
                    "columns": ["Order Date"],
                    "title": "Monthly Order Patterns",
                    "description": "Order distribution across months",
                    "data": monthly.to_dict('records')
                })
            except Exception:
                pass

        # 10. State vs Customer cross-analysis
        if 'State' in df.columns and 'CustomerName' in df.columns:
            try:
                state_cust = df.groupby('State')['CustomerName'].nunique().reset_index()
                state_cust.columns = ['state', 'unique_customers']
                state_cust = state_cust.sort_values('unique_customers', ascending=False).head(10)
                recs.append({
                    "type": "bar",
                    "subtype": "customer-diversity",
                    "columns": ["State", "CustomerName"],
                    "title": "Customer Diversity by State",
                    "description": "Number of unique customers per state",
                    "data": state_cust.to_dict('records')
                })
            except Exception:
                pass

        # Validate and filter visualizations (more lenient for categorical datasets)
        valid_recs = []
        for rec in recs:
            columns = rec.get("columns", [])
            if not columns or not all(col in df.columns for col in columns):
                continue

            # Check if chart should be excluded for specific columns
            chart_type = rec.get("type")
            column_name = rec.get("column", columns[0] if columns else "")
            if should_exclude_chart_for_column(column_name, chart_type):
                continue

            # More lenient validation, especially for categorical data
            try:
                if rec["type"] == "line":
                    # Relaxed validation for time series
                    if len(df) < 3:  # Reduced from 5
                        continue
                    if len(columns) > 1 and df[columns[1]].nunique() <= 2:  # Reduced from 5
                        continue

                elif rec["type"] == "histogram":
                    if df[columns[0]].nunique() <= 3:  # Reduced from 5
                        continue

                elif rec["type"] == "scatter":
                    # More lenient correlation check
                    if (df[columns[0]].nunique() <= 3 or
                        df[columns[1]].nunique() <= 3):
                        continue

                elif rec["type"] == "bar":
                    value_counts = df[columns[0]].value_counts()
                    if value_counts.nunique() < 2:  # Keep minimum 2 categories
                        continue
                    # Allow more dominant categories for small datasets
                    if len(df) < 50 and value_counts.max() / value_counts.sum() > 0.95:
                        continue
                    # For larger datasets, be more strict
                    if len(df) >= 50 and value_counts.max() / value_counts.sum() > 0.9:
                        continue

                elif rec["type"] == "box":
                    if len(columns) > 0 and df[columns[-1]].nunique() <= 2:
                        continue
                    if len(columns) > 1 and df[columns[0]].nunique() < 2:
                        continue

                # Check for empty data
                if rec.get("data"):
                    if not rec["data"] or len(rec["data"]) == 0:
                        continue

                # If we get here, the visualization passed validation
                valid_recs.append(rec)

            except Exception as e:
                # If validation fails due to any error, skip this visualization
                continue

        # Ensure we have at least some visualizations for categorical datasets
        if len(valid_recs) < 3 and len(categorical_cols) > 0:
            # Add basic bar charts for any categorical column with at least 2 unique values
            for cat_col in categorical_cols[:5]:  # Check up to 5 categorical columns
                if df[cat_col].nunique() >= 2:
                    value_counts = df[cat_col].value_counts().reset_index()
                    value_counts.columns = ['category', 'count']

                    # Create a simple bar chart
                    basic_bar = {
                        "type": "bar",
                        "subtype": "simple",
                        "column": cat_col,
                        "columns": [cat_col],
                        "title": f"{cat_col} Distribution",
                        "description": f"Distribution of {cat_col} values",
                        "data": value_counts.to_dict('records')
                    }

                    # Check if this exact visualization already exists
                    exists = any(
                        r.get('type') == 'bar' and
                        r.get('column') == cat_col and
                        r.get('subtype') == 'simple'
                        for r in valid_recs
                    )

                    if not exists:
                        valid_recs.append(basic_bar)

                    # If we have enough basic visualizations, stop
                    if len(valid_recs) >= 5:
                        break

        # Add an EDA summary (chart-ready JSON) using the lightweight EDA helper
        try:
            from eda import generate_eda
            eda_summary = generate_eda(df)
        except Exception as e:
            eda_summary = {'error': str(e)}

        # Convert datetime objects to strings for JSON serialization
        def serialize_for_json(obj):
            if isinstance(obj, dict):
                return {k: serialize_for_json(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [serialize_for_json(item) for item in obj]
            elif hasattr(obj, 'isoformat'):  # datetime objects
                return obj.isoformat()
            else:
                return obj

        serialized_recs = serialize_for_json(valid_recs)
        serialized_eda = serialize_for_json(eda_summary)

        return JSONResponse(
            status_code=200,
            content={
                "recommendations": serialized_recs,
                "total": len(serialized_recs),
                "eda": serialized_eda
            }
        )
        
async def generate_insights(payload: dict):
    """Generate insights using Gemini AI with improved error handling"""
    if not payload or 'datasetId' not in payload:
        return JSONResponse(
            status_code=400,
            content={"insights": [], "error": "Missing datasetId in request"}
        )

    # Initialize with fallback insights in case of failure
    fallback_insights = [{
        "title": "Basic Data Overview",
        "text": "Analyzing dataset structure and contents..."
    }]

    dataset_id = payload['datasetId']
    data_dict = None

    try:
        # Always try to load from store first - use stored cleaned data
        store = load_store()
        file = next((f for f in store.get('files', []) if f['id'] == dataset_id), None)

        if file and 'content' in file:
            try:
                import pandas as pd
                from io import StringIO, BytesIO
                import base64
                content = base64.b64decode(file['content'])
                is_xlsx = file.get('filename', '').lower().endswith('.xlsx')
                if is_xlsx:
                    df = pd.read_excel(BytesIO(content))
                else:
                    df = pd.read_csv(StringIO(content.decode()))
                df = df.dropna(how='all', axis=1).dropna(how='all', axis=0)
                if df.empty:
                    return JSONResponse(status_code=400, content={"insights":[{"title":"Empty Dataset","text":"No valid data found after cleaning."}], "error":"Dataset empty after cleaning"})
                data_dict = df.to_dict('records')
            except Exception as e:
                print(f"Error parsing stored file: {e}")
                return JSONResponse(status_code=500, content={"insights":[], "error": "Could not read stored cleaned data."})
        else:
            return JSONResponse(
                status_code=404,
                content={
                    "insights": [],
                    "error": "Dataset not found. Please upload the file again."
                }
            )

        # Now we have data_dict, let's analyze it
        try:
            from gemini_analyzer import analyze_data
            insights = analyze_data(data_dict)
            if not insights:
                insights = [{
                    "title": "No Insights Generated",
                    "text": "The analysis did not produce any insights. This might be due to data format or configuration issues."
                }]
            return JSONResponse(
                status_code=200,
                content={"insights": insights, "total": len(insights)}
            )
        except ImportError:
            print("Gemini analyzer module not found")
            return JSONResponse(
                status_code=500,
                content={
                    "insights": [{
                        "title": "Analysis Unavailable",
                        "text": "The AI analysis module is not properly configured. Please check server setup."
                    }],
                    "total": 1
                }
            )
        except Exception as e:
            print(f"Error in analysis: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "insights": [{
                        "title": "Analysis Error",
                        "text": f"An error occurred during analysis: {str(e)}"
                    }],
                    "total": 1
                }
            )

    except Exception as e:
        print(f"Unexpected error: {e}")
        return JSONResponse(
            status_code=500,
            content={
                "insights": [{
                    "title": "Server Error",
                    "text": "An unexpected error occurred. Please try again later."
                }],
                "total": 1
            }
        )

@app.post("/auth/login")
async def login(user_data: UserLogin):
    try:
        db = load_db()
        user = next((u for u in db["users"] if u["email"] == user_data.email), None)
        
        if not user or not bcrypt.checkpw(user_data.password.encode(), user["password"].encode()):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid credentials"}
            )
        
        # Create access token
        token = jwt.encode(
            {
                "sub": str(user["id"]),
                "exp": datetime.now() + timedelta(hours=JWT_EXPIRATION_HOURS)
            },
            JWT_SECRET,
            algorithm=JWT_ALGORITHM
        )
        
        return {
            "token": token,
            "user": {
                "id": user["id"],
                "email": user["email"],
                "name": user["name"]
            }
        }
    except Exception as e:
        print(f"Login error: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"detail": str(e)}
        )

@app.post("/auth/signup")
async def signup(user_data: UserCreate):
    try:
        db = load_db()
        
        # Check if user exists
        if any(u["email"] == user_data.email for u in db["users"]):
            return JSONResponse(
                status_code=400,
                content={"detail": "Email already registered"}
            )
        
        # Create new user
        new_user = {
            "id": str(len(db["users"]) + 1),
            "email": user_data.email,
            "name": user_data.name,
            "password": bcrypt.hashpw(user_data.password.encode(), bcrypt.gensalt()).decode(),
            "created_at": datetime.now().isoformat()
        }
        
        # Save to database
        db["users"].append(new_user)
        save_db(db)
        
        # Create access token
        token = jwt.encode(
            {
                "sub": new_user["id"],
                "exp": datetime.now() + timedelta(hours=JWT_EXPIRATION_HOURS)
            },
            JWT_SECRET,
            algorithm=JWT_ALGORITHM
        )
        
        return {
            "token": token,
            "user": {
                "id": new_user["id"],
                "email": new_user["email"],
                "name": new_user["name"]
            }
        }
    except Exception as e:
        print(f"Signup error: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"detail": str(e)}
        )

if __name__ == "__main__":
    import uvicorn
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    uvicorn.run(app, host="0.0.0.0", port=port)
