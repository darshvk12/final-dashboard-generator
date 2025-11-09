import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { FileSpreadsheet, Upload as UploadIcon, FileText, AlertCircle, ArrowLeft } from 'lucide-react';
import { toast } from 'sonner';
import Navbar from '@/components/Navbar';

const Upload = () => {
  const navigate = useNavigate();
  const [file, setFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);

  const isValidFileType = (file) => {
    const validTypes = ['text/csv', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'];
    const validExtensions = ['.csv', '.xlsx'];
    return validTypes.includes(file.type) || validExtensions.some(ext => file.name.toLowerCase().endsWith(ext));
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    
    const droppedFile = e.dataTransfer.files[0];
    if (droppedFile && isValidFileType(droppedFile)) {
      setFile(droppedFile);
    } else {
      toast.error('Please upload a CSV or Excel file');
    }
  };

  const handleFileChange = (e) => {
    const selectedFile = e.target.files[0];
    if (selectedFile && isValidFileType(selectedFile)) {
      setFile(selectedFile);
    } else {
      toast.error('Please upload a CSV or Excel file');
    }
  };

  const analyzeCsvFile = async (file) => {
    return new Promise((resolve, reject) => {
      // If the file is an Excel file, reject so caller can upload to backend
      if (file.name.toLowerCase().endsWith('.xlsx')) {
        reject(new Error('Excel files must be uploaded to the server'));
        return;
      }
      const reader = new FileReader();
      reader.onload = (event) => {
        const text = event.target.result;
        const lines = text.split('\n').filter(l => l.trim() !== '');
        const headers = lines.length > 0 ? lines[0].split(',') : [];
        resolve({
          rows: Math.max(0, lines.length - 1), // Subtract 1 for header row
          columns: headers.length,
          content: text,
          headers
        });
      };
      reader.onerror = (err) => reject(err);
      reader.readAsText(file);
    });
  };

  const handleUpload = async () => {
    if (!file) {
      toast.error('Please select a file to upload');
      return;
    }

    setUploading(true);

    try {
      // If Excel file, send to backend /upload endpoint (server will process and convert)
      if (file.name.toLowerCase().endsWith('.xlsx')) {
        const form = new FormData();
        form.append('file', file);
        // Upload to backend; backend get_current_user allows dev default auth if missing
        const resp = await fetch('http://localhost:8001/upload', {
          method: 'POST',
          body: form
        });
        if (!resp.ok) {
          const errorText = await resp.text();
          throw new Error(errorText || 'Server upload failed');
        }
        const data = await resp.json();
        toast.success('Excel file uploaded to server successfully!');
        navigate('/datasets');
        return;
      }

      // Otherwise handle as CSV locally
      const fileStats = await analyzeCsvFile(file);
      // Generate unique ID
      const fileId = `file_${Date.now()}`;
      const timestamp = new Date().toISOString();
      
      // Store minimal file info in localStorage to avoid quota limits
      try {
        const fileInfo = {
          id: fileId,
          filename: file.name,
          uploadedAt: timestamp,
          rows: fileStats.rows,
          columns: fileStats.columns,
          headers: fileStats.headers,
          content: fileStats.content
        };

        const existingFiles = JSON.parse(localStorage.getItem('uploadedFiles') || '[]');
        existingFiles.push(fileInfo);

        // Limit to last 5 files in localStorage
        if (existingFiles.length > 5) {
          existingFiles.splice(0, existingFiles.length - 5);
        }

        localStorage.setItem('uploadedFiles', JSON.stringify(existingFiles));
      } catch (error) {
        console.warn('Local storage failed, skipping file storage:', error);
        // Continue without storing - the file is still processed
      }
      toast.success('File uploaded successfully!');
      navigate('/datasets');
    } catch (error) {
      console.error('Upload error:', error);
      toast.error(error.message || 'Failed to process file');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      
      <div className="max-w-4xl mx-auto px-4 py-12">
        <div className="mb-6">
          <Button variant="ghost" onClick={() => navigate('/')}>
            <ArrowLeft className="w-4 h-4 mr-2" />
            Back to Home
          </Button>
        </div>
        <Card className="w-full">
          <CardHeader>
            <CardTitle>Upload Dataset</CardTitle>
            <CardDescription>
              Upload your CSV file to start analyzing your data
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div
              className={`border-2 border-dashed rounded-lg p-12 text-center ${
                dragOver ? 'border-blue-500 bg-blue-50' : 'border-gray-300'
              }`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={handleDrop}
            >
              {file ? (
                <div className="space-y-4">
                  <FileText className="w-12 h-12 mx-auto text-blue-500" />
                  <div>
                    <p className="text-lg font-medium">{file.name}</p>
                    <p className="text-sm text-gray-500">
                      {(file.size / 1024 / 1024).toFixed(2)} MB
                    </p>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <UploadIcon className="w-12 h-12 mx-auto text-gray-400" />
                  <div>
                    <p className="text-lg font-medium">
                      Drag and drop your CSV file here
                    </p>
                    <p className="text-sm text-gray-500">
                      or click to browse from your computer
                    </p>
                  </div>
                </div>
              )}
              
            </div>
            
            <div className="mt-4 text-center">
              <Input
                type="file"
                accept=".csv,.xlsx"
                className="hidden"
                onChange={handleFileChange}
                id="file-upload"
              />
              <Button variant="outline" onClick={() => document.getElementById('file-upload').click()}>
                Browse Files
              </Button>
            </div>

            {file && (
              <div className="mt-6 flex justify-end">
                <Button
                  onClick={handleUpload}
                  disabled={uploading}
                  className="w-full sm:w-auto"
                >
                  {uploading ? 'Uploading...' : 'Upload Dataset'}
                </Button>
              </div>
            )}

            <div className="mt-6 flex items-start space-x-2 text-sm text-gray-500">
              <AlertCircle className="w-4 h-4 mt-0.5" />
              <p>
                CSV and Excel (XLSX) files are supported. Make sure your file has headers and is
                properly formatted. Excel files will be converted to CSV format for analysis.
              </p>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default Upload;