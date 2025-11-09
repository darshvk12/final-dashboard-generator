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
      action: () => navigate('/upload'),
      color: 'from-blue-500 to-cyan-500',
      testId: 'upload-data-card'
    },
    {
      icon: Database,
      title: 'My Datasets',
      description: 'View and manage all your uploaded datasets',
      action: () => navigate('/datasets'),
      color: 'from-purple-500 to-pink-500',
      testId: 'my-datasets-card'
    },
    {
      icon: BarChart3,
      title: 'Analytics',
      description: 'Explore charts, statistics, and visualizations',
      action: () => navigate('/datasets'),
      color: 'from-pink-500 to-rose-500',
      testId: 'analytics-card'
    },
    {
      icon: Sparkles,
      title: 'AI Insights',
      description: 'Get AI-powered insights and recommendations',
      action: () => navigate('/datasets'),
      color: 'from-violet-500 to-purple-500',
      testId: 'ai-insights-card'
    }
  ];

  return (
    <div className="min-h-screen" style={{ background: 'linear-gradient(135deg, #f5f7fa 0%, #e9ecef 100%)' }}>
      <Navbar />
      
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="mb-12">
          <h1 className="text-4xl sm:text-5xl font-bold mb-4" style={{ fontFamily: 'Space Grotesk' }} data-testid="dashboard-welcome">
            Welcome back, <span className="gradient-text">{user?.name}</span>
          </h1>
          <p className="text-lg text-gray-600">
            Your AI-powered dashboard generator is ready. Start by uploading a dataset.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-2 gap-6 mb-12">
          {features.map((feature, index) => {
            const Icon = feature.icon;
            return (
              <Card
                key={index}
                className="cursor-pointer hover:shadow-xl transition-all duration-300 border-0"
                onClick={feature.action}
                data-testid={feature.testId}
                style={{
                  transform: 'scale(1)',
                  transition: 'transform 0.3s, box-shadow 0.3s'
                }}
                onMouseEnter={(e) => e.currentTarget.style.transform = 'translateY(-4px)'}
                onMouseLeave={(e) => e.currentTarget.style.transform = 'translateY(0)'}
              >
                <CardHeader>
                  <div className={`w-14 h-14 rounded-xl bg-gradient-to-br ${feature.color} flex items-center justify-center mb-4`}>
                    <Icon className="w-7 h-7 text-white" />
                  </div>
                  <CardTitle className="text-xl">{feature.title}</CardTitle>
                  <CardDescription className="text-base">{feature.description}</CardDescription>
                </CardHeader>
              </Card>
            );
          })}
        </div>

        <Card className="border-0 shadow-lg" style={{ background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' }}>
          <CardContent className="p-8">
            <div className="flex flex-col md:flex-row items-center justify-between gap-6">
              <div className="text-white">
                <h2 className="text-2xl font-bold mb-2">Ready to analyze your data?</h2>
                <p className="text-blue-100">Upload your first dataset and discover powerful insights</p>
              </div>
              <Button
                size="lg"
                onClick={() => navigate('/upload')}
                className="bg-white text-purple-600 hover:bg-gray-100 font-semibold"
                data-testid="get-started-button"
              >
                Get Started
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default Dashboard;
