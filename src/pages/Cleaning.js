import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Progress } from '@/components/ui/progress';
import { Download, ArrowRight, CheckCircle, Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import Navbar from '@/components/Navbar';

const Cleaning = () => {
  const { datasetId } = useParams();
  const navigate = useNavigate();
  const [currentStep, setCurrentStep] = useState(0);
  const [progress, setProgress] = useState(0);
  const [dataset, setDataset] = useState(null);
  const [cleaningComplete, setCleaningComplete] = useState(false);

  const steps = [
    { label: 'Loading the dataset', duration: 2000 },
    { label: 'Cleaning the dataset', duration: 3000 },
    { label: 'Almost done', duration: 1000 }
  ];

  useEffect(() => {
    if (datasetId) {
      fetchDataset();
    }
  }, [datasetId]);

  useEffect(() => {
    if (dataset && !cleaningComplete) {
      startCleaningProcess();
    }
  }, [dataset, cleaningComplete]);

  const fetchDataset = async () => {
    try {
      // First check if it's a local file
      const localFiles = JSON.parse(localStorage.getItem('uploadedFiles') || '[]');
      const localFile = localFiles.find(f => f.id === datasetId);

      if (localFile) {
        setDataset({
          id: localFile.id,
          name: localFile.filename,
          rows_count: localFile.rows || 0,
          columns_count: localFile.columns || 0,
          content: localFile.content || '',
          cleaning_info: {} // Local files don't have cleaning info
        });
      } else {
        // Fetch from backend
        const response = await fetch(`http://localhost:8000/files/${datasetId}`);
        if (response.ok) {
          const fileData = await response.json();
          setDataset({
            id: fileData.id,
            name: fileData.filename,
            rows_count: fileData.rows || 0,
            columns_count: fileData.columns || 0,
            content: fileData.content,
            cleaning_info: fileData.cleaning_info || {}
          });
        } else {
          toast.error('Dataset not found');
          navigate('/datasets');
        }
      }
    } catch (err) {
      console.error(err);
      toast.error('Failed to load dataset');
      navigate('/datasets');
    }
  };

  const startCleaningProcess = () => {
    let stepIndex = 0;
    let currentProgress = 0;

    const processStep = () => {
      if (stepIndex < steps.length) {
        setCurrentStep(stepIndex);
        const step = steps[stepIndex];
        const stepProgress = 100 / steps.length;

        // Animate progress for this step
        const interval = setInterval(() => {
          currentProgress += stepProgress / (step.duration / 100);
          if (currentProgress >= (stepIndex + 1) * stepProgress) {
            currentProgress = (stepIndex + 1) * stepProgress;
            clearInterval(interval);
            stepIndex++;
            if (stepIndex < steps.length) {
              setTimeout(processStep, 500); // Small delay between steps
            } else {
              setCleaningComplete(true);
            }
          }
          setProgress(Math.min(currentProgress, 100));
        }, 100);
      }
    };

    processStep();
  };

  const handleDownload = async (format) => {
    try {
      const response = await fetch(`http://localhost:8001/download/${datasetId}`);
      if (response.ok) {
        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${dataset.name.replace(/\.[^/.]+$/, '')}_cleaned.${format}`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
        toast.success(`Cleaned data downloaded as ${format.toUpperCase()}`);
      } else {
        toast.error('Failed to download cleaned data');
      }
    } catch (error) {
      console.error('Download failed', error);
      toast.error('Failed to download cleaned data');
    }
  };

  const handleProceed = () => {
    navigate(`/analytics/${datasetId}`);
  };

  if (!dataset) {
    return (
      <div className="min-h-screen bg-gray-50">
        <Navbar />
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
          <div className="flex justify-center items-center h-64">
            <Loader2 className="w-8 h-8 animate-spin" />
            <span className="ml-2">Loading...</span>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="mb-6">
          <Button variant="ghost" onClick={() => navigate('/datasets')}>
            <ArrowRight className="w-4 h-4 mr-2 rotate-180" />
            Back to Datasets
          </Button>
        </div>

        <Card className="max-w-2xl mx-auto">
          <CardHeader>
            <CardTitle>Data Cleaning in Progress</CardTitle>
            <CardDescription>
              Preparing your dataset "{dataset.name}" for analysis
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-6">
            {!cleaningComplete ? (
              <>
                <div className="space-y-4">
                  <div className="flex items-center space-x-3">
                    <div className="flex-shrink-0">
                      {currentStep >= 0 ? (
                        <CheckCircle className="w-6 h-6 text-green-500" />
                      ) : (
                        <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
                      )}
                    </div>
                    <span className="text-lg font-medium">Loading the dataset</span>
                  </div>

                  <div className="flex items-center space-x-3">
                    <div className="flex-shrink-0">
                      {currentStep >= 1 ? (
                        <CheckCircle className="w-6 h-6 text-green-500" />
                      ) : currentStep === 0 ? (
                        <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
                      ) : (
                        <div className="w-6 h-6 rounded-full border-2 border-gray-300" />
                      )}
                    </div>
                    <span className="text-lg font-medium">Cleaning the dataset</span>
                  </div>

                  <div className="flex items-center space-x-3">
                    <div className="flex-shrink-0">
                      {currentStep >= 2 ? (
                        <CheckCircle className="w-6 h-6 text-green-500" />
                      ) : currentStep === 1 ? (
                        <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
                      ) : (
                        <div className="w-6 h-6 rounded-full border-2 border-gray-300" />
                      )}
                    </div>
                    <span className="text-lg font-medium">Almost done</span>
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="flex justify-between text-sm text-gray-600">
                    <span>Progress</span>
                    <span>{Math.round(progress)}%</span>
                  </div>
                  <Progress value={progress} className="w-full" />
                </div>
              </>
            ) : (
              <div className="space-y-6">
                <div className="text-center">
                  <CheckCircle className="w-16 h-16 text-green-500 mx-auto mb-4" />
                  <h3 className="text-xl font-semibold text-green-700">Cleaning Complete!</h3>
                  <p className="text-gray-600 mt-2">
                    Your dataset has been cleaned and is ready for analysis.
                  </p>
                </div>

                <div className="space-y-4">
                  <div>
                    <h4 className="font-medium mb-2">Download Cleaned Data</h4>
                    <div className="flex gap-2">
                      <Button
                        variant="outline"
                        onClick={() => handleDownload('csv')}
                        className="flex-1"
                      >
                        <Download className="w-4 h-4 mr-2" />
                        Download as CSV
                      </Button>
                      <Button
                        variant="outline"
                        onClick={() => handleDownload('xlsx')}
                        className="flex-1"
                      >
                        <Download className="w-4 h-4 mr-2" />
                        Download as Excel
                      </Button>
                    </div>
                  </div>

                  <Button
                    onClick={handleProceed}
                    className="w-full bg-primary hover:bg-primary/90"
                  >
                    <ArrowRight className="w-4 h-4 mr-2" />
                    Proceed for Visualizations
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default Cleaning;
