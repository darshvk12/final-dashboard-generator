import requests
import sys
import json
import os
import tempfile
import pandas as pd
from datetime import datetime

class DashboardAPITester:
    def __init__(self, base_url="https://smartdash-12.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.token = None
        self.user_id = None
        self.tests_run = 0
        self.tests_passed = 0
        self.dataset_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, files=None):
        """Run a single API test"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if files:
                # Remove Content-Type for file uploads
                headers.pop('Content-Type', None)
                
            if method == 'GET':
                response = requests.get(url, headers=headers)
            elif method == 'POST':
                if files:
                    response = requests.post(url, files=files, headers=headers)
                else:
                    response = requests.post(url, json=data, headers=headers)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=headers)
            elif method == 'DELETE':
                response = requests.delete(url, headers=headers)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    print(f"   Response: {json.dumps(response_data, indent=2)[:200]}...")
                    return True, response_data
                except:
                    return True, {}
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Error: {response.text}")
                return False, {}

        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_signup(self, name, email, password):
        """Test user signup"""
        success, response = self.run_test(
            "User Signup",
            "POST",
            "auth/signup",
            200,
            data={"name": name, "email": email, "password": password}
        )
        if success and 'token' in response:
            self.token = response['token']
            self.user_id = response['user']['id']
            print(f"   User ID: {self.user_id}")
            return True
        return False

    def test_login(self, email, password):
        """Test user login"""
        success, response = self.run_test(
            "User Login",
            "POST",
            "auth/login",
            200,
            data={"email": email, "password": password}
        )
        if success and 'token' in response:
            self.token = response['token']
            self.user_id = response['user']['id']
            print(f"   User ID: {self.user_id}")
            return True
        return False

    def test_upload_csv(self):
        """Test CSV file upload"""
        # Create a sample CSV file
        sample_data = {
            'name': ['Alice', 'Bob', 'Charlie', 'Diana', 'Eve'],
            'age': [25, 30, 35, 28, 32],
            'salary': [50000, 60000, 70000, 55000, 65000],
            'department': ['IT', 'HR', 'IT', 'Finance', 'IT']
        }
        df = pd.DataFrame(sample_data)
        
        # Create temporary CSV file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            df.to_csv(f.name, index=False)
            csv_path = f.name

        try:
            with open(csv_path, 'rb') as f:
                files = {'file': ('test_data.csv', f, 'text/csv')}
                success, response = self.run_test(
                    "CSV File Upload",
                    "POST",
                    "upload",
                    200,
                    files=files
                )
                if success and 'id' in response:
                    self.dataset_id = response['id']
                    print(f"   Dataset ID: {self.dataset_id}")
                    return True
        finally:
            os.unlink(csv_path)
        
        return False

    def test_get_datasets(self):
        """Test getting user datasets"""
        success, response = self.run_test(
            "Get Datasets",
            "GET",
            "datasets",
            200
        )
        if success and isinstance(response, list):
            print(f"   Found {len(response)} datasets")
            return True
        return False

    def test_get_eda(self):
        """Test getting EDA results"""
        if not self.dataset_id:
            print("❌ No dataset ID available for EDA test")
            return False
            
        success, response = self.run_test(
            "Get EDA Results",
            "GET",
            f"eda/{self.dataset_id}",
            200
        )
        if success and 'summary_stats' in response:
            print(f"   EDA contains: {list(response.keys())}")
            return True
        return False

    def test_chart_data(self):
        """Test chart data generation"""
        if not self.dataset_id:
            print("❌ No dataset ID available for chart test")
            return False
            
        chart_configs = [
            {"chart_type": "bar", "x_column": "department", "y_column": "salary"},
            {"chart_type": "scatter", "x_column": "age", "y_column": "salary"},
            {"chart_type": "pie", "x_column": "department"}
        ]
        
        for config in chart_configs:
            success, response = self.run_test(
                f"Chart Data - {config['chart_type']}",
                "POST",
                f"chart-data/{self.dataset_id}",
                200,
                data=config
            )
            if not success:
                return False
        return True

    def test_ai_insights(self):
        """Test AI insights generation"""
        if not self.dataset_id:
            print("❌ No dataset ID available for insights test")
            return False
            
        # First check if insights exist
        success, response = self.run_test(
            "Get Existing Insights",
            "GET",
            f"insights/{self.dataset_id}",
            200
        )
        
        # Generate new insights
        success, response = self.run_test(
            "Generate AI Insights",
            "POST",
            f"insights/{self.dataset_id}",
            200
        )
        if success and 'insight' in response:
            print(f"   Insight preview: {response['insight'][:100]}...")
            return True
        return False

    def test_invalid_auth(self):
        """Test invalid authentication"""
        # Save current token
        original_token = self.token
        self.token = "invalid_token"
        
        success, response = self.run_test(
            "Invalid Auth Test",
            "GET",
            "datasets",
            401
        )
        
        # Restore token
        self.token = original_token
        return success

def main():
    print("🚀 Starting AI Dashboard API Tests")
    print("=" * 50)
    
    # Setup
    tester = DashboardAPITester()
    timestamp = datetime.now().strftime('%H%M%S')
    test_email = f"test_user_{timestamp}@example.com"
    test_password = "TestPass123!"
    test_name = f"Test User {timestamp}"

    # Test sequence
    tests = [
        # Authentication tests
        lambda: tester.test_signup(test_name, test_email, test_password),
        lambda: tester.test_invalid_auth(),
        
        # Data management tests
        lambda: tester.test_upload_csv(),
        lambda: tester.test_get_datasets(),
        lambda: tester.test_get_eda(),
        
        # Analytics tests
        lambda: tester.test_chart_data(),
        lambda: tester.test_ai_insights(),
        
        # Login test with existing user
        lambda: tester.test_login(test_email, test_password),
    ]

    # Run all tests
    for test in tests:
        try:
            if not test():
                print(f"\n⚠️  Test failed, continuing with remaining tests...")
        except Exception as e:
            print(f"\n💥 Test error: {str(e)}")

    # Print results
    print("\n" + "=" * 50)
    print(f"📊 Test Results: {tester.tests_passed}/{tester.tests_run} passed")
    
    if tester.tests_passed == tester.tests_run:
        print("🎉 All tests passed!")
        return 0
    else:
        print(f"⚠️  {tester.tests_run - tester.tests_passed} tests failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())