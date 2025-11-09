import pandas as pd
import numpy as np
from typing import Dict, Any, List


def profile_basic(df: pd.DataFrame) -> Dict[str, Any]:
    """Return basic profiling info for a DataFrame suitable for JSON transport."""
    info = {
        'shape': df.shape,
        'memory_usage': int(df.memory_usage(deep=True).sum()) if not df.empty else 0,
        'dtypes': {str(k): str(v) for k, v in df.dtypes.items()},
        'columns': list(df.columns),
        'num_columns': int(df.select_dtypes(include=[np.number]).shape[1]),
        'cat_columns': int(df.select_dtypes(include=['object', 'category']).shape[1]),
        'datetime_columns': int(df.select_dtypes(include=['datetime']).shape[1])
    }
    return info


def missing_summary(df: pd.DataFrame) -> List[Dict[str, Any]]:
    cols = []
    total = len(df)
    for c in df.columns:
        miss = int(df[c].isnull().sum())
        cols.append({'column': c, 'missing': miss, 'missing_percent': round(100 * miss / max(1, total), 2)})
    return cols


def top_categorical_distributions(df: pd.DataFrame, top_n: int = 10) -> Dict[str, List[Dict[str, Any]]]:
    out = {}
    cat_cols = df.select_dtypes(include=['object', 'category']).columns.tolist()[:5]
    for c in cat_cols:
        vc = df[c].fillna('<<MISSING>>').value_counts().head(top_n)
        out[c] = [{'category': str(k), 'count': int(v)} for k, v in vc.items()]
    return out


def numeric_stats(df: pd.DataFrame) -> Dict[str, Dict[str, Any]]:
    out = {}
    num_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    for c in num_cols:
        s = df[c].dropna()
        out[c] = {
            'count': int(s.count()),
            'mean': float(s.mean()) if not s.empty else None,
            'median': float(s.median()) if not s.empty else None,
            'std': float(s.std()) if not s.empty else None,
            'min': float(s.min()) if not s.empty else None,
            'max': float(s.max()) if not s.empty else None,
            'skew': float(s.skew()) if not s.empty else None
        }
    return out


def correlations(df: pd.DataFrame, min_abs_corr: float = 0.2) -> List[Dict[str, Any]]:
    num = df.select_dtypes(include=[np.number])
    if num.shape[1] < 2:
        return []
    corr = num.corr().abs()
    pairs = []
    cols = corr.columns.tolist()
    for i in range(len(cols)):
        for j in range(i+1, len(cols)):
            val = float(corr.iloc[i, j])
            if abs(val) >= min_abs_corr:
                pairs.append({'x': cols[i], 'y': cols[j], 'corr': round(val, 3)})
    pairs = sorted(pairs, key=lambda r: -r['corr'])
    return pairs


def time_series_summaries(df: pd.DataFrame) -> List[Dict[str, Any]]:
    out = []
    dt_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    num_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    for dt in dt_cols[:2]:
        for num in num_cols[:3]:
            temp = df[[dt, num]].dropna().copy()
            if temp.empty:
                continue
            agg = temp.groupby(dt)[num].agg(['mean', 'sum', 'count']).reset_index()
            out.append({'date_col': dt, 'metric': num, 'data': agg.to_dict('records')})
    return out


def column_chart_suitability(df: pd.DataFrame, max_unique_for_bar: int = 50) -> Dict[str, bool]:
    """Determines if a column is suitable for standard bar/hist/scatter charts."""
    suitability = {}
    total_rows = len(df)

    # Do not check if the DataFrame is too small
    if total_rows < 10:
        return {c: True for c in df.columns}

    for c in df.columns:
        dtype = df[c].dtype
        unique_count = df[c].nunique(dropna=False)
        is_suitable = True

        # Rule 1: Low Variation (causes "empty" or single-bar visuals)
        # If less than 2 unique values, it is not suitable for most charts.
        if unique_count < 2:
            is_suitable = False

        # Rule 2: High Cardinality (causes "unnecessary" or ID-like visuals)
        elif dtype == object or dtype.name in ('category', 'bool'):
            # Too many unique values for a categorical bar/histogram
            if unique_count > max_unique_for_bar and unique_count < total_rows * 0.9:
                is_suitable = False

        # Rule 3: ID-like Numerical Columns
        elif np.issubdtype(dtype, np.number):
            # If the column is mostly unique values (ID-like)
            unique_ratio = unique_count / max(1, total_rows)
            if unique_ratio > 0.95:
                is_suitable = False

        suitability[c] = is_suitable
    return suitability


def generate_eda(df: pd.DataFrame) -> Dict[str, Any]:
    """High-level EDA producing summaries and chart-ready payloads (JSON-friendly)."""
    if df is None:
        return {}
    res = {
        'basic': profile_basic(df),
        'missing': missing_summary(df),
        'top_cats': top_categorical_distributions(df, top_n=10),
        'numeric_stats': numeric_stats(df),
        'correlations': correlations(df),
        'time_series': time_series_summaries(df),
        'chart_suitability': column_chart_suitability(df) # <-- Add this line
    }
    return res
