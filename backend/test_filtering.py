import sys
import os
sys.path.append(os.path.dirname(__file__))

from gemini_analyzer import recommend_visualizations

# Mock recommendations to test filtering logic using the updated suitability-based filtering
def mock_recommend_visualizations(data, max_charts=5):
    # Simulate some recommendations that might come from Gemini
    mock_recs = [
        {"type": "bar", "columns": ["order id", "sales"], "title": "Sales by Order ID", "description": "Bar chart showing sales per order ID."},
        {"type": "line", "columns": ["order date", "sales"], "title": "Sales Over Time", "description": "Line chart of sales by order date."},
        {"type": "scatter", "columns": ["sales", "quantity"], "title": "Sales vs Quantity", "description": "Scatter plot of sales vs quantity."},
        {"type": "histogram", "columns": ["product"], "title": "Product Distribution", "description": "Histogram of product categories."},
    ]

    import pandas as pd
    from eda import column_chart_suitability

    df = pd.DataFrame(data) if data else pd.DataFrame()

    # Use column_chart_suitability to determine exclusions
    suitability = column_chart_suitability(df)

    # Mandatory excludes (e.g., 'order id', 'order date') regardless of suitability
    MANDATORY_EXCLUDE = {'order id', 'order date'}

    valid_recommendations = []
    for rec in mock_recs[:max_charts]:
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

# Test data 1: Dataset with 'order id' and 'order date' columns
data1 = [
    {"order id": 1, "order date": "2023-01-01", "sales": 100},
    {"order id": 2, "order date": "2023-01-02", "sales": 200},
]

# Test data 2: Dataset with other columns
data2 = [
    {"product": "A", "sales": 100, "quantity": 10},
    {"product": "B", "sales": 200, "quantity": 20},
]

# Test data 3: Empty dataset
data3 = []

# Test data 4: Dataset with only excluded columns
data4 = [
    {"order id": 1, "order date": "2023-01-01"},
    {"order id": 2, "order date": "2023-01-02"},
]

# Test data 5: Mixed columns
data5 = [
    {"order id": 1, "product": "A", "sales": 100},
    {"order id": 2, "product": "B", "sales": 200},
]

def test_recommendations(data, test_name):
    print(f"\n--- Testing {test_name} ---")
    result = mock_recommend_visualizations(data, max_charts=5)
    print(f"Result: {result}")
    if 'recommendations' in result:
        recs = result['recommendations']
        print(f"Number of recommendations: {len(recs)}")
        for rec in recs:
            print(f"  - Type: {rec.get('type')}, Columns: {rec.get('columns')}, Title: {rec.get('title')}")
    else:
        print("No 'recommendations' key in result")

# Run tests
test_recommendations(data1, "Dataset with order id and order date")
test_recommendations(data2, "Dataset with other columns")
test_recommendations(data3, "Empty dataset")
test_recommendations(data4, "Dataset with only excluded columns")
test_recommendations(data5, "Mixed columns")
