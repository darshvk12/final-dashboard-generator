from fastapi import FastAPI, APIRouter, HTTPException, UploadFile, File, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timezone, timedelta
import bcrypt
import jwt
import pandas as pd
import numpy as np
import json
import asyncio
# from emergentintegrations.llm.chat import LlmChat, UserMessage

def clean_and_normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Clean and normalize the DataFrame"""
    # Make a copy
    df_clean = df.copy()

    # Remove duplicate rows
    initial_rows = len(df_clean)
    df_clean = df_clean.drop_duplicates()
    duplicates_removed = initial_rows - len(df_clean)

    # Handle missing values
    missing_info = {}
    for col in df_clean.columns:
        missing_count = df_clean[col].isnull().sum()
        if missing_count > 0:
            if df_clean[col].dtype in ['int64', 'float64']:
                # Fill numeric with median
                median_val = df_clean[col].median()
                df_clean[col] = df_clean[col].fillna(median_val)
                missing_info[col] = f"Filled {missing_count} missing values with median {median_val}"
            else:
                # Fill categorical with mode
                mode_val = df_clean[col].mode()
                if not mode_val.empty:
                    df_clean[col] = df_clean[col].fillna(mode_val[0])
                    missing_info[col] = f"Filled {missing_count} missing values with mode '{mode_val[0]}'"
                else:
                    missing_info[col] = f"{missing_count} missing values (no mode available)"

    # Normalize column names (remove extra spaces, lowercase)
    df_clean.columns = df_clean.columns.str.strip().str.lower()

    return df_clean, {
        'duplicates_removed': duplicates_removed,
        'missing_handled': missing_info,
        'columns_normalized': True
    }

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create uploads directory
UPLOADS_DIR = ROOT_DIR / 'uploads'
UPLOADS_DIR.mkdir(exist_ok=True)

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'your-secret-key-change-in-production')
JWT_ALGORITHM = 'HS256'
JWT_EXPIRATION_HOURS = 24

security = HTTPBearer()

app = FastAPI()

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],  # Add any other ports you need
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api_router = APIRouter(prefix="/api")

# Models
class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class User(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    email: str
    name: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class TokenResponse(BaseModel):
    token: str
    user: User

class Dataset(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    filename: str
    original_filename: str
    upload_date: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    rows: int
    columns: int
    column_names: List[str]

class EDAResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    dataset_id: str
    summary_stats: Dict[str, Any]
    correlations: Dict[str, Any]
    missing_values: Dict[str, int]
    column_types: Dict[str, str]

class AIInsight(BaseModel):
    model_config = ConfigDict(extra="ignore")
    dataset_id: str
    insight: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ChartConfig(BaseModel):
    chart_type: str
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    columns: Optional[List[str]] = None

# Helper functions
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def create_token(user_id: str) -> str:
    expiration = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS)
    payload = {
        'user_id': user_id,
        'exp': expiration
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    try:
        token = credentials.credentials
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload['user_id']
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

def perform_eda(df: pd.DataFrame) -> Dict[str, Any]:
    """Perform exploratory data analysis"""
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = df.select_dtypes(exclude=[np.number]).columns.tolist()
    
    # Summary statistics
    summary_stats = {}
    for col in numeric_cols:
        summary_stats[col] = {
            'mean': float(df[col].mean()),
            'median': float(df[col].median()),
            'std': float(df[col].std()),
            'min': float(df[col].min()),
            'max': float(df[col].max()),
            'q25': float(df[col].quantile(0.25)),
            'q75': float(df[col].quantile(0.75))
        }
    
    # Correlation matrix
    correlations = {}
    if len(numeric_cols) > 1:
        corr_matrix = df[numeric_cols].corr()
        correlations = corr_matrix.to_dict()
    
    # Missing values
    missing_values = df.isnull().sum().to_dict()
    missing_values = {k: int(v) for k, v in missing_values.items()}
    
    # Column types
    column_types = {col: 'numeric' if col in numeric_cols else 'categorical' for col in df.columns}
    
    return {
        'summary_stats': summary_stats,
        'correlations': correlations,
        'missing_values': missing_values,
        'column_types': column_types,
        'numeric_columns': numeric_cols,
        'categorical_columns': categorical_cols
    }

async def generate_ai_insights(dataset_id: str, eda_data: Dict[str, Any], df_head: str) -> str:
    """Generate AI insights using Gemini"""
    try:
        chat = LlmChat(
            api_key=os.environ.get('EMERGENT_LLM_KEY'),
            session_id=f"insights-{dataset_id}",
            system_message="You are a data analysis expert. Provide concise, actionable insights about datasets."
        ).with_model("gemini", "gemini-2.5-pro")
        
        prompt = f"""Analyze this dataset and provide 3-5 key insights:

Dataset Preview:
{df_head}

Summary Statistics:
{json.dumps(eda_data['summary_stats'], indent=2)}

Missing Values:
{json.dumps(eda_data['missing_values'], indent=2)}

Provide insights about:
1. Key trends and patterns
2. Notable correlations
3. Data quality issues
4. Actionable recommendations

Keep it concise and business-focused."""
        
        user_message = UserMessage(text=prompt)
        response = await chat.send_message(user_message)
        return response
    except Exception as e:
        logging.error(f"AI insights generation failed: {e}")
        return "AI insights generation is temporarily unavailable. Please try again later."

# Auth Routes
@api_router.post("/auth/signup", response_model=TokenResponse)
async def signup(user_data: UserCreate):
    # Check if user exists
    existing = await db.users.find_one({'email': user_data.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create user
    user = User(
        email=user_data.email,
        name=user_data.name
    )
    user_dict = user.model_dump()
    user_dict['password_hash'] = hash_password(user_data.password)
    user_dict['created_at'] = user_dict['created_at'].isoformat()
    
    await db.users.insert_one(user_dict)
    
    token = create_token(user.id)
    return TokenResponse(token=token, user=user)

@api_router.post("/auth/login", response_model=TokenResponse)
async def login(credentials: UserLogin):
    user_doc = await db.users.find_one({'email': credentials.email})
    if not user_doc or not verify_password(credentials.password, user_doc['password_hash']):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    user = User(
        id=user_doc['id'],
        email=user_doc['email'],
        name=user_doc['name'],
        created_at=datetime.fromisoformat(user_doc['created_at'])
    )
    
    token = create_token(user.id)
    return TokenResponse(token=token, user=user)

# Dataset Routes
@api_router.post("/upload", response_model=Dataset)
async def upload_file(file: UploadFile = File(...), user_id: str = Depends(get_current_user)):
    if not file.filename.endswith(('.csv', '.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="Only CSV and Excel files are supported")
    
    # Generate unique filename
    file_ext = Path(file.filename).suffix
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = UPLOADS_DIR / unique_filename
    
    # Save file
    content = await file.read()
    with open(file_path, 'wb') as f:
        f.write(content)
    
    # Read and analyze file
    try:
        if file_ext == '.csv':
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path)

        # Clean and normalize the data
        df_clean, cleaning_info = clean_and_normalize(df)

        # Save the cleaned data back to file
        if file_ext == '.csv':
            df_clean.to_csv(file_path, index=False)
        else:
            df_clean.to_excel(file_path, index=False)

        # Create dataset record with cleaned data info
        dataset = Dataset(
            user_id=user_id,
            filename=unique_filename,
            original_filename=file.filename,
            rows=len(df_clean),
            columns=len(df_clean.columns),
            column_names=df_clean.columns.tolist()
        )

        dataset_dict = dataset.model_dump()
        dataset_dict['upload_date'] = dataset_dict['upload_date'].isoformat()
        dataset_dict['cleaning_info'] = cleaning_info
        await db.datasets.insert_one(dataset_dict)

        # Perform EDA on cleaned data
        eda_results = perform_eda(df_clean)
        eda_results['dataset_id'] = dataset.id
        await db.eda_results.insert_one(eda_results)

        return dataset
    except Exception as e:
        # Clean up file if processing fails
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Error processing file: {str(e)}")

@api_router.get("/datasets", response_model=List[Dataset])
async def get_datasets(user_id: str = Depends(get_current_user)):
    datasets = await db.datasets.find({'user_id': user_id}, {'_id': 0}).to_list(1000)
    for ds in datasets:
        if isinstance(ds['upload_date'], str):
            ds['upload_date'] = datetime.fromisoformat(ds['upload_date'])
    return datasets

@api_router.get("/eda/{dataset_id}")
async def get_eda(dataset_id: str, user_id: str = Depends(get_current_user)):
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    eda = await db.eda_results.find_one({'dataset_id': dataset_id}, {'_id': 0})
    if not eda:
        raise HTTPException(status_code=404, detail="EDA results not found")
    
    return eda

@api_router.post("/chart-data/{dataset_id}")
async def get_chart_data(dataset_id: str, config: ChartConfig, user_id: str = Depends(get_current_user)):
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Load data
    file_path = UPLOADS_DIR / dataset['filename']
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Data file not found")
    
    try:
        if dataset['filename'].endswith('.csv'):
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path)
        
        # Validate columns exist
        if config.x_column and config.x_column not in df.columns:
            raise HTTPException(status_code=400, detail=f"Column '{config.x_column}' not found")
        if config.y_column and config.y_column not in df.columns:
            raise HTTPException(status_code=400, detail=f"Column '{config.y_column}' not found")
        
        # Generate chart data based on type
        if config.chart_type == 'bar' and config.x_column and config.y_column:
            # Check if y_column is numeric
            if not pd.api.types.is_numeric_dtype(df[config.y_column]):
                raise HTTPException(status_code=400, detail=f"Column '{config.y_column}' must be numeric for bar chart")
            
            # Limit data points for performance
            data = df.groupby(config.x_column)[config.y_column].sum().reset_index().head(50)
            return {
                'x': data[config.x_column].astype(str).tolist(),
                'y': data[config.y_column].tolist(),
                'type': 'bar'
            }
        elif config.chart_type == 'line' and config.x_column and config.y_column:
            # Check if y_column is numeric
            if not pd.api.types.is_numeric_dtype(df[config.y_column]):
                raise HTTPException(status_code=400, detail=f"Column '{config.y_column}' must be numeric for line chart")
            
            # Limit data points
            sample = df[[config.x_column, config.y_column]].head(100)
            return {
                'x': sample[config.x_column].astype(str).tolist(),
                'y': sample[config.y_column].tolist(),
                'type': 'scatter',
                'mode': 'lines'
            }
        elif config.chart_type == 'scatter' and config.x_column and config.y_column:
            # Check if both columns are numeric
            if not pd.api.types.is_numeric_dtype(df[config.x_column]):
                raise HTTPException(status_code=400, detail=f"Column '{config.x_column}' must be numeric for scatter plot")
            if not pd.api.types.is_numeric_dtype(df[config.y_column]):
                raise HTTPException(status_code=400, detail=f"Column '{config.y_column}' must be numeric for scatter plot")
            
            # Limit data points
            sample = df[[config.x_column, config.y_column]].head(200)
            return {
                'x': sample[config.x_column].tolist(),
                'y': sample[config.y_column].tolist(),
                'type': 'scatter',
                'mode': 'markers'
            }
        elif config.chart_type == 'pie' and config.x_column:
            value_counts = df[config.x_column].value_counts().head(10)  # Limit to top 10
            return {
                'labels': value_counts.index.astype(str).tolist(),
                'values': value_counts.values.tolist(),
                'type': 'pie'
            }
        else:
            raise HTTPException(status_code=400, detail="Invalid chart configuration: missing required columns")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error generating chart: {str(e)}")

@api_router.post("/insights/{dataset_id}")
async def generate_insights(dataset_id: str, user_id: str = Depends(get_current_user)):
    # Check if insights already exist
    existing = await db.insights.find_one({'dataset_id': dataset_id})
    if existing:
        return {'insight': existing['insight']}
    
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    
    # Get EDA results
    eda = await db.eda_results.find_one({'dataset_id': dataset_id})
    if not eda:
        raise HTTPException(status_code=404, detail="EDA results not found")
    
    # Load data preview
    file_path = UPLOADS_DIR / dataset['filename']
    if dataset['filename'].endswith('.csv'):
        df = pd.read_csv(file_path)
    else:
        df = pd.read_excel(file_path)
    
    df_head = df.head(5).to_string()
    
    # Generate insights
    insight_text = await generate_ai_insights(dataset_id, eda, df_head)
    
    # Save insights
    insight = AIInsight(dataset_id=dataset_id, insight=insight_text)
    insight_dict = insight.model_dump()
    insight_dict['generated_at'] = insight_dict['generated_at'].isoformat()
    await db.insights.insert_one(insight_dict)
    
    return {'insight': insight_text}

@api_router.get("/insights/{dataset_id}")
async def get_insights(dataset_id: str, user_id: str = Depends(get_current_user)):
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    insight = await db.insights.find_one({'dataset_id': dataset_id}, {'_id': 0})
    if not insight:
        return {'insight': None}

    return {'insight': insight['insight']}

@api_router.get("/files/{dataset_id}")
async def get_file(dataset_id: str, user_id: str = Depends(get_current_user)):
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    file_path = UPLOADS_DIR / dataset['filename']
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        # Read file content
        with open(file_path, 'rb') as f:
            content = f.read()

        # Encode to base64
        import base64
        encoded_content = base64.b64encode(content).decode('utf-8')

        return {
            'id': dataset['id'],
            'filename': dataset['original_filename'],
            'content': encoded_content,
            'rows': dataset['rows'],
            'columns': dataset['columns'],
            'cleaning_info': dataset.get('cleaning_info', {})
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading file: {str(e)}")

@api_router.get("/download/{dataset_id}")
async def download_file(dataset_id: str, user_id: str = Depends(get_current_user)):
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    file_path = UPLOADS_DIR / dataset['filename']
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path=file_path,
        filename=f"{dataset['original_filename'].rsplit('.', 1)[0]}_cleaned.csv",
        media_type='text/csv'
    )

@api_router.post("/generate-visualizations")
async def generate_visualizations(dataset_id: str, user_id: str = Depends(get_current_user)):
    # Verify ownership
    dataset = await db.datasets.find_one({'id': dataset_id, 'user_id': user_id})
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

    # Load cleaned data from stored file
    file_path = UPLOADS_DIR / dataset['filename']
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Data file not found")

    try:
        if dataset['filename'].endswith('.csv'):
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path)

        data = df.to_dict('records')
        from gemini_analyzer import recommend_visualizations
        result = recommend_visualizations(data, max_charts=5)
        return result
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error generating visualizations: {str(e)}")

app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()