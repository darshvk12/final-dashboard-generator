import React, { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { FileSpreadsheet, ArrowRight, Trash2, ArrowLeft } from "lucide-react";
import { toast } from "sonner";
import Navbar from "@/components/Navbar";

const DatasetList = () => {
  const navigate = useNavigate();
  const [datasets, setDatasets] = useState([]);
  const [deletingId, setDeletingId] = useState(null);

  useEffect(() => {
    // Load datasets from both local storage and backend
    const loadDatasets = async () => {
      let allDatasets = [];

      // Load from localStorage
      let storedDatasets = JSON.parse(
        localStorage.getItem("uploadedFiles") || "[]",
      );

      allDatasets = [...storedDatasets];

      // Also fetch from backend server
      try {
        const response = await fetch('http://localhost:8001/files', {
          method: 'GET',
          headers: {
            'Authorization': `Bearer ${localStorage.getItem('token') || ''}`
          }
        });

        if (response.ok) {
          const backendData = await response.json();
          const backendFiles = backendData.files || [];

          // Convert backend files to match local format
          const formattedBackendFiles = backendFiles.map(file => ({
            id: file.id,
            filename: file.filename,
            uploadedAt: file.uploaded_at,
            rows: file.rows || 0,
            columns: file.columns || 0,
            headers: file.headers || [],
            source: 'backend' // Mark as backend file
          }));

          // Merge with local files, avoiding duplicates by ID
          const localIds = new Set(allDatasets.map(d => d.id));
          const uniqueBackendFiles = formattedBackendFiles.filter(f => !localIds.has(f.id));

          allDatasets = [...allDatasets, ...uniqueBackendFiles];
        }
      } catch (error) {
        console.warn('Failed to fetch backend files:', error);
        // Continue with local files only
      }

      setDatasets(allDatasets);
    };

    loadDatasets();

    // Listen for storage changes
    const handleStorageChange = () => loadDatasets();
    window.addEventListener("storage", handleStorageChange);

    return () => {
      window.removeEventListener("storage", handleStorageChange);
    };
  }, []);

  const handleDeleteDataset = async (datasetId, source) => {
    if (!window.confirm('Are you sure you want to delete this dataset? This action cannot be undone.')) {
      return;
    }

    setDeletingId(datasetId);

    try {
      if (source === 'backend') {
        // Delete from backend
        const response = await fetch(`http://localhost:8001/files/${datasetId}`, {
          method: 'DELETE',
          headers: {
            'Authorization': `Bearer ${localStorage.getItem('token') || ''}`
          }
        });

        if (!response.ok) {
          throw new Error('Failed to delete from server');
        }
      } else {
        // Delete from local storage
        const localFiles = JSON.parse(localStorage.getItem('uploadedFiles') || '[]');

        // Remove from localStorage
        const updatedLocalFiles = localFiles.filter(f => f.id !== datasetId);
        localStorage.setItem('uploadedFiles', JSON.stringify(updatedLocalFiles));
      }

      // Update local state
      setDatasets(prev => prev.filter(d => d.id !== datasetId));
      toast.success('Dataset deleted successfully');

    } catch (error) {
      console.error('Delete error:', error);
      toast.error('Failed to delete dataset');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="mb-6">
          <Button variant="ghost" onClick={() => navigate('/')}>
            <ArrowLeft className="w-4 h-4 mr-2" />
            Back to Home
          </Button>
        </div>
        <div className="flex justify-between items-center mb-8">
          <div>
            <h1 className="text-2xl font-semibold">
              My <span className="text-primary">Datasets</span>
            </h1>
            <p className="text-gray-500 mt-1">
              {datasets.length} datasets uploaded
            </p>
          </div>
          <Button
            onClick={() => navigate("/upload")}
            className="bg-primary hover:bg-primary/90"
          >
            Upload New
          </Button>
        </div>

        {datasets.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {datasets.map((dataset) => (
              <Card key={dataset.id} className="overflow-hidden">
                <CardContent className="p-6">
                  <div className="flex items-center space-x-4">
                    <FileSpreadsheet size={24} className="text-primary" />
                            <div className="flex-1">
                              <h3 className="text-lg font-medium">{dataset.filename}</h3>
                              <p className="text-sm text-gray-500">
                                {dataset.uploadedAt ? new Date(dataset.uploadedAt).toLocaleString() : ''}
                              </p>

                              <div className="mt-4 grid grid-cols-2 gap-6 text-sm text-gray-600">
                                <div className="flex items-center space-x-2">
                                  <div className="text-xs text-gray-400">Rows</div>
                                  <div className="font-semibold text-lg">{dataset.rows ?? dataset.rows_count ?? 0}</div>
                                </div>
                                <div className="flex items-center space-x-2">
                                  <div className="text-xs text-gray-400">Columns</div>
                                  <div className="font-semibold text-lg">{dataset.columns ?? dataset.columns_count ?? 0}</div>
                                </div>
                              </div>
                            </div>

                            <div className="flex items-center space-x-2">
                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => navigate(`/cleaning/${dataset.id}`)}
                                aria-label={`View analytics for ${dataset.filename}`}
                              >
                                <ArrowRight size={20} />
                              </Button>

                              <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => handleDeleteDataset(dataset.id, dataset.source)}
                                disabled={deletingId === dataset.id}
                                className="text-red-500 hover:text-red-700 hover:bg-red-50"
                                aria-label={`Delete ${dataset.filename}`}
                              >
                                <Trash2 size={20} />
                              </Button>
                            </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        ) : (
          <div className="text-center py-12">
            <p className="text-gray-500">No datasets uploaded yet.</p>
            <Button onClick={() => navigate("/upload")} className="mt-4">
              Upload Your First Dataset
            </Button>
          </div>
        )}
      </div>
    </div>
  );
};

export default DatasetList;
