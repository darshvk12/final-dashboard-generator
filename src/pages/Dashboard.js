import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Upload, Database, BarChart3, LogOut, Sparkles } from 'lucide-react';
import Navbar from '@/components/Navbar';

const Dashboard = () => {
  const navigate = useNavigate();
  const { user } = useAuth();

  const features = [
    {
      icon: Upload,
      title: 'Upload Data',
      description: 'Upload CSV or Excel files to get started with analysis',
      action: () => navigate('/upload')
    },
    {
      icon: Database,
      title: 'My Datasets',
      description: 'View and manage all your uploaded datasets',
      action: () => navigate('/datasets')
    },
    {
      icon: BarChart3,
      title: 'Analytics',
      description: 'Explore charts, statistics, and visualizations',
      action: () => navigate('/analytics')
    },
    {
      icon: Sparkles,
      title: 'AI Insights',
      description: 'Get AI-powered insights and recommendations',
      action: () => navigate('/analytics')
    }
  ];

  return (
    <div className="min-h-screen bg-white">
      <Navbar />
      
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="space-y-8">
          <div>
            <h1 className="text-4xl font-bold text-gray-900">Welcome back, <span className="text-primary">{user?.name}</span></h1>
            <p className="mt-4 text-lg text-gray-600">Your AI-powered dashboard generator is ready. Start by uploading a dataset.</p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            {features.map((feature, index) => (
              <Card 
                key={index}
                className="cursor-pointer transition-all hover:shadow-lg border border-gray-100"
                onClick={feature.action}
              >
                <CardContent className="p-6">
                  <div className="flex flex-col space-y-4">
                    <div className="w-12 h-12 rounded-xl bg-primary/10 flex items-center justify-center">
                      <feature.icon className="w-6 h-6 text-primary" />
                    </div>
                    <h2 className="text-xl font-semibold">{feature.title}</h2>
                    <p className="text-gray-500">{feature.description}</p>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          <div className="bg-primary rounded-lg p-8 text-white">
            <div className="flex flex-col md:flex-row justify-between items-center gap-6">
              <div>
                <h2 className="text-2xl font-bold">Ready to analyze your data?</h2>
                <p className="mt-2 text-primary-foreground/90">Upload your first dataset and discover powerful insights</p>
              </div>
              <Button 
                onClick={() => navigate('/upload')}
                variant="secondary" 
                size="lg"
                className="bg-white text-primary hover:bg-gray-100"
              >
                Get Started
              </Button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
};

export default Dashboard;