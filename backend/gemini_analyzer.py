import google.generativeai as genai
import pandas as pd
import os
from typing import List, Dict, Any
import numpy as np
import json
from eda import column_chart_suitability

# Configure Gemini AI with error checking
API_KEY = os.getenv('GOOGLE_AI_KEY')
if not API_KEY:
    # Try loading from .env file
    try:
        from dotenv import load_dotenv
        load_dotenv()
        API_KEY = os.getenv('GOOGLE_AI_KEY')
    except ImportError:
        pass

if not API_KEY:
    print("Warning: GOOGLE_AI_KEY environment variable not set")

try:
    genai.configure(api_key=API_KEY or '')
    model = genai.GenerativeModel('gemini-pro')
except Exception as e:
    print(f"Error initializing Gemini AI: {str(e)}")
    model = None


def analyze_data(data: List[Dict[str, Any]], sample_size: int = 1000) -> List[Dict[str, str]]:
    """
    Analyze data using Gemini AI and generate insights. Falls back to basic analysis if AI is unavailable.
    """
    try:
        df = pd.DataFrame(data)
        if len(df) > sample_size:
            df = df.sample(n=sample_size, random_state=42)

        basic_stats = df.describe(include=[np.number])
        categorical_stats = df.describe(include=[object])
        numeric_df = df.select_dtypes(include=[np.number])
        correlations = numeric_df.corr().round(2) if len(numeric_df.columns) > 1 else pd.DataFrame()
        missing_values = df.isnull().sum()
        column_types = df.dtypes.to_dict()

        if model and API_KEY:
            context = f"""
            You are an expert data analyst. Analyze this dataset and provide clear, actionable insights.

            Dataset Overview:
            - Shape: {df.shape}
            - Columns: {list(df.columns)}
            - Numeric columns: {list(df.select_dtypes(include=[np.number]).columns)}
            - Categorical columns: {list(df.select_dtypes(include=[object]).columns)}

            Basic Statistics:
            {basic_stats.to_string()}

            Categorical Statistics:
            {categorical_stats.to_string()}

            Correlations:
            {correlations.to_string()}

            Missing Values:
            {missing_values.to_string()}

            Provide 3-5 key insights about this dataset, focusing on patterns, anomalies, and actionable recommendations.
            Format each insight as a title followed by a brief description.
            """

            response = model.generate_content(context)
            if response and response.text:
                insights_text = response.text.strip()
                insights_list = []

                sections = []
                current_section = []

                for line in insights_text.split('\n'):
                    if line.strip() and not line.startswith(' ') and not line.startswith('#') and not ':' in line:
                        if current_section:
                            sections.append('\n'.join(current_section))
                        current_section = [line]
                    elif current_section:
                        current_section.append(line)

                if current_section:
                    sections.append('\n'.join(current_section))

                for section in sections:
                    lines = section.strip().split('\n')
                    if not lines:
                        continue
                    title = lines[0].strip().rstrip(':')
                    text = '\n'.join(lines[1:]).strip()
                    if title and text:
                        insights_list.append({"title": title, "text": text})

                if not insights_list:
                    lines = insights_text.split('\n')
                    findings = []
                    current_finding = None
                    for line in lines:
                        if line.strip():
                            if line.startswith(('- ', '* ', '1.', '2.', '3.', '4.', '5.')):
                                if current_finding:
                                    findings.append(current_finding)
                                current_finding = line.lstrip('- *123456789.').strip()
                            elif current_finding:
                                current_finding += ' ' + line.strip()
                    if current_finding:
                        findings.append(current_finding)
                    for i, finding in enumerate(findings, 1):
                        if ':' in finding:
                            title, text = finding.split(':', 1)
                        else:
                            title = f"Key Finding {i}"
                            text = finding
                        insights_list.append({"title": title.strip(), "text": text.strip()})

                if insights_list:
                    return insights_list

        # Fallback: Generate basic insights without AI
        insights_list = []

        # Insight 1: Dataset overview
        insights_list.append({
            "title": "Dataset Overview",
            "text": f"This dataset contains {df.shape[0]} rows and {df.shape[1]} columns. It includes {len(df.select_dtypes(include=[np.number]).columns)} numeric columns and {len(df.select_dtypes(include=[object]).columns)} categorical columns."
        })

        # Insight 2: Missing values
        total_missing = missing_values.sum()
        if total_missing > 0:
            insights_list.append({
                "title": "Data Quality",
                "text": f"There are {total_missing} missing values across the dataset ({(total_missing / (df.shape[0] * df.shape[1]) * 100):.1f}%). Consider data cleaning or imputation."
            })
        else:
            insights_list.append({
                "title": "Data Quality",
                "text": "The dataset has no missing values, indicating good data completeness."
            })

        # Insight 3: Categorical distributions
        cat_cols = df.select_dtypes(include=[object]).columns
        if len(cat_cols) > 0:
            # Skip Order ID and Order Date for insights
            filtered_cat_cols = [col for col in cat_cols if col.lower() not in ['order id', 'order date']]
            if filtered_cat_cols:
                top_cat = filtered_cat_cols[0]
                top_values = df[top_cat].value_counts().head(3)
                insights_list.append({
                    "title": f"Top Categories in {top_cat}",
                    "text": f"The most common values in {top_cat} are: {', '.join([f'{k} ({v})' for k, v in top_values.items()])}."
                })

        # Insight 4: State distribution
        if 'State' in df.columns:
            state_counts = df['State'].value_counts().head(5)
            insights_list.append({
                "title": "State Distribution",
                "text": f"The most common states are: {', '.join([f'{k} ({v})' for k, v in state_counts.items()])}."
            })

        # Insight 5: City distribution
        if 'City' in df.columns:
            city_counts = df['City'].value_counts().head(5)
            insights_list.append({
                "title": "City Distribution",
                "text": f"The most common cities are: {', '.join([f'{k} ({v})' for k, v in city_counts.items()])}."
            })

        # Insight 6: Numeric correlations (if any numeric columns exist)
        num_cols = df.select_dtypes(include=[np.number]).columns
        if len(num_cols) >= 2:
            corr_matrix = df[num_cols].corr()
            max_corr = corr_matrix.abs().unstack().sort_values(ascending=False).drop_duplicates().head(1)
            if not max_corr.empty:
                col1, col2 = max_corr.index[0]
                corr_val = max_corr.values[0]
                insights_list.append({
                    "title": "Strongest Correlation",
                    "text": f"The strongest correlation is between {col1} and {col2} with a coefficient of {corr_val:.2f}."
                })

# Insight 7: Recommendations
        insights_list.append({
            "title": "Recommendations",
            "text": "Consider visualizing the data using charts like histograms for distributions, bar charts for categorical data, and scatter plots for correlations. Enable AI analysis for more advanced insights."
        })

        return insights_list

    except Exception as e:
        print(f"Error generating insights: {str(e)}")
        return [{
            "title": "Analysis Error",
            "text": (f"Could not generate insights: {str(e)}. "
                     "Please check your data and try again.")
        }]


def recommend_visualizations(data: List[Dict[str, Any]], max_charts: int = 5) -> Dict[str, List[Dict[str, Any]]]:
    """
    Recommend visualizations based on data characteristics.
    """
    df = None
    try:
        df = pd.DataFrame(data)
        if not model or not API_KEY:
            raise ValueError("Gemini AI not properly configured. Check GOOGLE_AI_KEY.")
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        categorical_cols = df.select_dtypes(include=[object]).columns

        correlations = None
        if len(numeric_cols) > 1:
            correlations = df[numeric_cols].corr()

        context = f"""
        You are a data visualization expert. Recommend up to {max_charts} visualizations for this dataset.

        Dataset columns: {list(df.columns)}
        Numeric columns: {list(numeric_cols)}
        Categorical columns: {list(categorical_cols)}

        IMPORTANT: Do NOT recommend any visualizations that include 'Order ID' or 'Order Date' columns, as these are not suitable for meaningful charts. Focus on other columns like CustomerName, State, City, etc.

        For each recommendation, provide:
        - type: The chart type (e.g., bar, line, scatter, histogram, pie)
        - columns: List of columns to use (comma-separated)
        - title: A descriptive title
        - description: A brief explanation of what the chart shows

        Return the recommendations as a valid JSON array of objects.
        """

        response = model.generate_content(context)
        content = response.text

        import re
        json_match = re.search(r'\[.*\]', content, re.DOTALL)
        if json_match:
            recommendations = json.loads(json_match.group())
        else:
            recommendations = []
            current_rec = {}
            for line in content.split('\n'):
                line = line.strip()
                if not line:
                    if current_rec:
                        recommendations.append(current_rec)
                        current_rec = {}
                elif line.lower().startswith(('chart', 'type', 'visualization')):
                    if current_rec:
                        recommendations.append(current_rec)
                    current_rec = {"type": line.split(':')[-1].strip().lower()}
                elif ':' in line:
                    key, value = line.split(':', 1)
                    key = key.strip().lower()
                    if key in ['columns', 'variables', 'fields']:
                        current_rec['columns'] = [c.strip() for c in value.split(',')]
                    elif key in ['title', 'name']:
                        current_rec['title'] = value.strip()
                    elif key in ['description', 'explanation', 'purpose']:
                        current_rec['description'] = value.strip()
            if current_rec:
                recommendations.append(current_rec)

        # Use column_chart_suitability to determine exclusions
        suitability = column_chart_suitability(df)

        # Mandatory excludes (e.g., 'order id', 'order date') regardless of suitability
        MANDATORY_EXCLUDE = {'order id', 'order date'}

        valid_recommendations = []
        for rec in recommendations[:max_charts]:
            if not all(k in rec for k in ['type', 'columns', 'title', 'description']):
                continue
            rec['columns'] = [col for col in rec['columns'] if col in df.columns]
            if not rec['columns']:
                continue

            # Check if any column in the recommendation is unsuitable or mandatory excluded
            contains_excluded_col = False
            for col_name in rec['columns']:
                if col_name.lower() in MANDATORY_EXCLUDE or not suitability.get(col_name, True):
                    contains_excluded_col = True
                    break

            # If an excluded column is found, skip the entire recommendation
            if contains_excluded_col:
                continue

            # If all checks pass, add to the valid list
            valid_recommendations.append(rec)

        return {"recommendations": valid_recommendations}

    except Exception as e:
        print(f"Error recommending visualizations: {str(e)}")
        # Fallback recommendations with filtering
        fallback_recs = []
        if df is not None:
            COLUMNS_TO_EXCLUDE = {'order id', 'order date'}
            numeric_cols = df.select_dtypes(include=[np.number]).columns
            categorical_cols = df.select_dtypes(include=[object]).columns

            # Filter out excluded columns from categorical columns
            filtered_categorical = [col for col in categorical_cols if col.lower() not in COLUMNS_TO_EXCLUDE]

            # Try to create a fallback recommendation using non-excluded columns
            if len(filtered_categorical) >= 1:
                # Histogram for categorical data
                col = filtered_categorical[0]
                fallback_recs.append({
                    "type": "histogram",
                    "columns": [col],
                    "title": f"Distribution of {col}",
                    "description": f"Histogram showing the distribution of {col}. Enable Gemini for AI-powered recommendations."
                })

            if len(filtered_categorical) >= 2:
                # Bar chart for two categorical columns
                col1, col2 = filtered_categorical[:2]
                fallback_recs.append({
                    "type": "bar",
                    "columns": [col1, col2],
                    "title": f"{col1} vs {col2}",
                    "description": f"Bar chart comparing {col1} and {col2}. Enable Gemini for AI-powered recommendations."
                })

            if len(numeric_cols) >= 2:
                # Scatter plot for numeric data
                col1, col2 = numeric_cols[:2]
                if col1.lower() not in COLUMNS_TO_EXCLUDE and col2.lower() not in COLUMNS_TO_EXCLUDE:
                    fallback_recs.append({
                        "type": "scatter",
                        "columns": [col1, col2],
                        "title": f"{col1} vs {col2}",
                        "description": f"Scatter plot showing relationship between {col1} and {col2}. Enable Gemini for AI-powered recommendations."
                    })

        return {"recommendations": fallback_recs}
