import sys
import os
sys.path.append(os.path.dirname(__file__))

import pandas as pd
from gemini_analyzer import recommend_visualizations

# Load the real orders.csv data
csv_path = os.path.join(os.path.dirname(__file__), 'uploads', '1_20251107_112444_Orders.csv')
df = pd.read_csv(csv_path)
data = df.to_dict('records')

print("Columns in orders.csv:", list(df.columns))
print("First few rows:")
for i, row in enumerate(data[:3]):
    print(f"Row {i}: {row}")

# Test the filtering logic manually with mock recommendations
def test_filtering_with_real_data():
    # Mock recommendations that might come from Gemini
    mock_recs = [
        {"type": "bar", "columns": ["Order ID", "State"], "title": "Orders by State", "description": "Bar chart showing orders per state."},
        {"type": "line", "columns": ["Order Date", "City"], "title": "Orders Over Time", "description": "Line chart of orders by date."},
        {"type": "scatter", "columns": ["CustomerName", "State"], "title": "Customer Distribution", "description": "Scatter plot of customers by state."},
        {"type": "histogram", "columns": ["City"], "title": "City Distribution", "description": "Histogram of orders by city."},
    ]

    # Apply the same filtering logic as in the function
    COLUMNS_TO_EXCLUDE = {'order id', 'order date'}

    valid_recommendations = []
    for rec in mock_recs:
        if not all(k in rec for k in ['type', 'columns', 'title', 'description']):
            continue
        rec['columns'] = [col for col in rec['columns'] if col in df.columns]
        if not rec['columns']:
            continue

        # Check if any column in the recommendation is in the exclusion list
        contains_excluded_col = False
        for col_name in rec['columns']:
            if col_name.lower() in COLUMNS_TO_EXCLUDE:
                contains_excluded_col = True
                break

        # If an excluded column is found, skip the entire recommendation
        if contains_excluded_col:
            print(f"Excluding recommendation: {rec['title']} because it contains excluded column: {[col for col in rec['columns'] if col.lower() in COLUMNS_TO_EXCLUDE]}")
            continue

        # If all checks pass, add to the valid list
        valid_recommendations.append(rec)

    return {"recommendations": valid_recommendations}

print("\n--- Testing filtering logic with real data ---")
result = test_filtering_with_real_data()
print("Result:", result)

if 'recommendations' in result:
    recs = result['recommendations']
    print(f"Number of recommendations: {len(recs)}")
    for rec in recs:
        print(f"  - Type: {rec.get('type')}, Columns: {rec.get('columns')}, Title: {rec.get('title')}")
else:
    print("No 'recommendations' key in result")

print("\n--- Calling recommend_visualizations (fallback) ---")
result = recommend_visualizations(data, max_charts=5)
print("Result:", result)

if 'recommendations' in result:
    recs = result['recommendations']
    print(f"Number of recommendations: {len(recs)}")
    for rec in recs:
        print(f"  - Type: {rec.get('type')}, Columns: {rec.get('columns')}, Title: {rec.get('title')}")
else:
    print("No 'recommendations' key in result")
