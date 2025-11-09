import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { toast } from 'sonner';
import { FileSpreadsheet, Calendar, Columns, Rows, ArrowRight, Upload } from 'lucide-react';
import Navbar from '@/components/Navbar';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;

const DatasetList = () => {
  const navigate = useNavigate();
  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchDatasets();
  }, []);

  const fetchDatasets = async () => {
    try {
      const response = await axios.get(`${API}/datasets`);
      setDatasets(response.data);
    } catch (error) {
      toast.error('Failed to load datasets');
    } finally {
      setLoading(false);
    }
  };

  const formatDate = (dateString) => {
    return new Date(dateString).toLocaleDateString('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  return (
    <div className="min-h-screen" style={{ background: 'linear-gradient(135deg, #f5f7fa 0%, #e9ecef 100%)' }}>
      <Navbar />
      
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="flex justify-between items-center mb-8">
          <div>
            <h1 className="text-4xl font-bold mb-2" style={{ fontFamily: 'Space Grotesk' }} data-testid="datasets-title">
              My <span className="gradient-text">Datasets</span>
            </h1>
            <p className="text-lg text-gray-600">
              {datasets.length} dataset{datasets.length !== 1 ? 's' : ''} uploaded
            </p>
          </div>
          <Button
            onClick={() => navigate('/upload')}
            size="lg"
            style={{ background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' }}
            data-testid="upload-new-button"
          >
            <Upload className="w-5 h-5 mr-2" />
            Upload New
          </Button>
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-purple-600"></div>
            <p className="mt-4 text-gray-600">Loading datasets...</p>
          </div>
        ) : datasets.length === 0 ? (
          <Card className="border-0 shadow-lg text-center py-12">
            <CardContent>
              <FileSpreadsheet className="w-20 h-20 text-gray-400 mx-auto mb-4" />
              <h3 className="text-2xl font-semibold mb-2">No datasets yet</h3>
              <p className="text-gray-600 mb-6">Upload your first dataset to get started</p>
              <Button
                onClick={() => navigate('/upload')}
                size="lg"
                style={{ background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' }}
                data-testid="upload-first-button"
              >
                Upload Dataset
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {datasets.map((dataset, index) => (
              <Card
                key={dataset.id}
                className="border-0 shadow-lg hover:shadow-xl transition-all duration-300 cursor-pointer"
                onClick={() => navigate(`/analytics/${dataset.id}`)}
                data-testid={`dataset-card-${index}`}
                style={{
                  transform: 'scale(1)',
                  transition: 'transform 0.3s, box-shadow 0.3s'
                }}
                onMouseEnter={(e) => e.currentTarget.style.transform = 'translateY(-4px)'}
                onMouseLeave={(e) => e.currentTarget.style.transform = 'translateY(0)'}
              >
                <CardHeader>
                  <div className="flex items-start justify-between mb-2">
                    <div className="w-12 h-12 rounded-lg bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center flex-shrink-0">
                      <FileSpreadsheet className="w-6 h-6 text-white" />
                    </div>
                    <Badge variant="secondary">{dataset.original_filename.split('.').pop().toUpperCase()}</Badge>
                  </div>
                  <CardTitle className="text-lg truncate" title={dataset.original_filename}>
                    {dataset.original_filename}
                  </CardTitle>
                  <CardDescription className="flex items-center gap-1 text-sm">
                    <Calendar className="w-4 h-4" />
                    {formatDate(dataset.upload_date)}
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 gap-4 mb-4">
                    <div className="flex items-center gap-2">
                      <Rows className="w-4 h-4 text-gray-500" />
                      <div>
                        <p className="text-xs text-gray-500">Rows</p>
                        <p className="font-semibold">{dataset.rows.toLocaleString()}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Columns className="w-4 h-4 text-gray-500" />
                      <div>
                        <p className="text-xs text-gray-500">Columns</p>
                        <p className="font-semibold">{dataset.columns}</p>
                      </div>
                    </div>
                  </div>
                  <Button
                    variant="ghost"
                    className="w-full"
                    onClick={(e) => {
                      e.stopPropagation();
                      navigate(`/analytics/${dataset.id}`);
                    }}
                    data-testid={`view-analytics-${index}`}
                  >
                    View Analytics
                    <ArrowRight className="w-4 h-4 ml-2" />
                  </Button>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export default DatasetList;
