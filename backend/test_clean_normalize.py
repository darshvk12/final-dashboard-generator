#!/usr/bin/env python3
"""
Comprehensive test script for the clean_and_normalize function.
Tests various scenarios including edge cases, data types, and integration.
"""

import pandas as pd
import numpy as np
import sys
import os
from pathlib import Path

# Add the backend directory to Python path to import the function
sys.path.insert(0, str(Path(__file__).parent))

from simple_server import clean_and_normalize

def test_basic_functionality():
    """Test basic cleaning and normalization with missing values."""
    print("Testing basic functionality...")

    # Create test DataFrame with missing values
    df = pd.DataFrame({
        'numeric_col': [1, 2, np.nan, 4, 5],
        'categorical_col': ['A', 'B', np.nan, 'A', 'C'],
        'perfect_col': [10, 20, 30, 40, 50]
    })

    df_clean, info = clean_and_normalize(df)

    # Assertions
    assert df_clean.shape == (5, 3), f"Expected shape (5, 3), got {df_clean.shape}"
    assert df_clean.isnull().sum().sum() == 0, "Should have no missing values"
    assert info['missing_values_before'] == 2, f"Expected 2 missing values before, got {info['missing_values_before']}"
    assert info['missing_values_after'] == 0, f"Expected 0 missing values after, got {info['missing_values_after']}"
    assert len(info['numeric_columns_normalized']) > 0, "Should have normalized numeric columns"

    print("✓ Basic functionality test passed")

def test_edge_cases():
    """Test edge cases: empty DataFrame, all-null columns, single values."""
    print("Testing edge cases...")

    # Empty DataFrame
    df_empty = pd.DataFrame()
    df_clean, info = clean_and_normalize(df_empty)
    assert df_clean.empty, "Empty DataFrame should remain empty"

    # All-null column
    df_null = pd.DataFrame({
        'all_null': [np.nan, np.nan, np.nan],
        'valid': [1, 2, 3]
    })
    df_clean, info = clean_and_normalize(df_null)
    assert 'all_null' not in df_clean.columns, "All-null column should be dropped"
    assert df_clean.shape == (3, 1), f"Expected shape (3, 1), got {df_clean.shape}"

    # Single value column
    df_single = pd.DataFrame({
        'single': [1, 1, 1, 1],
        'varying': [1, 2, 3, 4]
    })
    df_clean, info = clean_and_normalize(df_single)
    assert df_clean.shape == (4, 1), "Single-value column should be removed"
    assert 'varying' in df_clean.columns, "Varying column should remain"

    print("✓ Edge cases test passed")

def test_data_types():
    """Test different data types and special characters."""
    print("Testing data types...")

    df = pd.DataFrame({
        'integers': [1, 2, 3, 4, 5],
        'floats': [1.1, 2.2, np.nan, 4.4, 5.5],
        'strings': ['hello', 'world', 'test', np.nan, 'data'],
        'special_chars': ['a@b.com', 'test#123', 'val&ue', np.nan, 'normál']
    })

    df_clean, info = clean_and_normalize(df)

    # Check that numeric columns are normalized
    assert len(info['numeric_columns_normalized']) == 2, f"Expected 2 normalized columns, got {len(info['numeric_columns_normalized'])}"

    # Check that categorical missing values are filled
    assert df_clean['strings'].isnull().sum() == 0, "Categorical missing values should be filled"
    assert df_clean['special_chars'].isnull().sum() == 0, "Special character missing values should be filled"

    print("✓ Data types test passed")

def test_normalization_preservation():
    """Test that normalization preserves relative relationships."""
    print("Testing normalization preservation...")

    df = pd.DataFrame({
        'values': [10, 20, 30, 40, 50]
    })

    df_clean, info = clean_and_normalize(df)

    # Check that the normalized values are in the range [0, 1]
    assert df_clean['values'].min() >= 0.0, "Min value should be >= 0"
    assert df_clean['values'].max() <= 1.0, "Max value should be <= 1"

    # Check that relative order is preserved (ranking)
    original_ranks = df['values'].rank().tolist()
    normalized_ranks = df_clean['values'].rank().tolist()
    assert original_ranks == normalized_ranks, "Relative ordering should be preserved"

    # Check that the differences are proportional
    original_diffs = [df['values'].iloc[i] - df['values'].iloc[i-1] for i in range(1, len(df))]
    normalized_diffs = [df_clean['values'].iloc[i] - df_clean['values'].iloc[i-1] for i in range(1, len(df_clean))]

    # All differences should be positive and equal (since it's linear scaling)
    assert all(d > 0 for d in original_diffs), "Original differences should be positive"
    assert all(d > 0 for d in normalized_diffs), "Normalized differences should be positive"

    # The ratio of differences should be constant (linear scaling)
    diff_ratios = [n/o for n, o in zip(normalized_diffs, original_diffs)]
    # All ratios should be approximately equal
    first_ratio = diff_ratios[0]
    for ratio in diff_ratios[1:]:
        assert abs(ratio - first_ratio) < 1e-10, f"Scaling should be linear: {ratio} vs {first_ratio}"

    print("✓ Normalization preservation test passed")

def test_large_dataset():
    """Test with a larger dataset to ensure performance."""
    print("Testing large dataset...")

    np.random.seed(42)
    df = pd.DataFrame({
        'numeric1': np.random.randn(1000),
        'numeric2': np.random.randn(1000) * 100,
        'categorical': np.random.choice(['A', 'B', 'C', 'D'], 1000),
        'missing_numeric': np.random.randn(1000),
        'missing_cat': np.random.choice(['X', 'Y', 'Z'], 1000)
    })

    # Introduce some missing values
    df.loc[np.random.choice(df.index, 50, replace=False), 'missing_numeric'] = np.nan
    df.loc[np.random.choice(df.index, 30, replace=False), 'missing_cat'] = np.nan

    df_clean, info = clean_and_normalize(df)

    assert df_clean.shape[0] >= 950, f"Too many rows dropped: {df_clean.shape[0]}"
    assert df_clean.isnull().sum().sum() == 0, "Should have no missing values"
    assert len(info['numeric_columns_normalized']) > 0, "Should have normalized columns"

    print("✓ Large dataset test passed")

def test_error_handling():
    """Test error handling for invalid inputs."""
    print("Testing error handling...")

    # Test with None input
    try:
        clean_and_normalize(None)
        assert False, "Should raise error for None input"
    except Exception:
        pass  # Expected

    # Test with non-DataFrame input
    try:
        clean_and_normalize("not a dataframe")
        assert False, "Should raise error for non-DataFrame input"
    except Exception:
        pass  # Expected

    print("✓ Error handling test passed")

def run_all_tests():
    """Run all test functions."""
    print("Running comprehensive tests for clean_and_normalize function...\n")

    test_functions = [
        test_basic_functionality,
        test_edge_cases,
        test_data_types,
        test_normalization_preservation,
        test_large_dataset,
        test_error_handling
    ]

    passed = 0
    failed = 0

    for test_func in test_functions:
        try:
            test_func()
            passed += 1
        except Exception as e:
            print(f"✗ {test_func.__name__} failed: {e}")
            failed += 1

    print(f"\nTest Results: {passed} passed, {failed} failed")

    if failed == 0:
        print("🎉 All tests passed!")
        return True
    else:
        print("❌ Some tests failed.")
        return False

if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
