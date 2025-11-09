import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import axios from 'axios';
import { BarChart, Bar, LineChart, Line, ScatterChart, Scatter, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Badge } from '@/components/ui/badge';
import { toast } from 'sonner';
import { BarChart3, TrendingUp, PieChart as PieChartIcon, Sparkles, Loader2 } from 'lucide-react';
import Navbar from '@/components/Navbar';

const COLORS = ['#667eea', '#764ba2', '#f093fb', '#4facfe', '#43e97b', '#fa709a'];

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;

const Analytics = () => {
  const { datasetId } = useParams();
  const [eda, setEda] = useState(null);
  const [insights, setInsights] = useState(null);
  const [loading, setLoading] = useState(true);
  const [generatingInsights, setGeneratingInsights] = useState(false);
  
  // Chart configuration
  const [chartConfig, setChartConfig] = useState({
    chartType: 'bar',
    xColumn: '',
    yColumn: ''
  });
  const [chartData, setChartData] = useState(null);

  useEffect(() => {
    fetchEDA();
    fetchInsights();
  }, [datasetId]);

  const fetchEDA = async () => {
    try {
      const response = await axios.get(`${API}/eda/${datasetId}`);
      setEda(response.data);
      
      // Set default columns for chart
      if (response.data.numeric_columns.length > 0) {
        setChartConfig({
          chartType: 'bar',
          xColumn: response.data.numeric_columns[0],
          yColumn: response.data.numeric_columns[1] || response.data.numeric_columns[0]
        });
      }
    } catch (error) {
      toast.error('Failed to load analysis data');
    } finally {
      setLoading(false);
    }
  };

  const fetchInsights = async () => {
    try {
      const response = await axios.get(`${API}/insights/${datasetId}`);
      setInsights(response.data.insight);
    } catch (error) {
      console.error('Failed to fetch insights:', error);
    }
  };

  const generateInsights = async () => {
    setGeneratingInsights(true);
    try {
      const response = await axios.post(`${API}/insights/${datasetId}`);
      setInsights(response.data.insight);
      toast.success('AI insights generated!');
    } catch (error) {
      toast.error('Failed to generate insights');
    } finally {
      setGeneratingInsights(false);
    }
  };

  const generateChart = async () => {
    if (!chartConfig.xColumn) {
      toast.error('Please select columns for the chart');
      return;
    }

    try {
      const response = await axios.post(`${API}/chart-data/${datasetId}`, chartConfig);
      setChartData(response.data);
    } catch (error) {
      toast.error('Failed to generate chart');
    }
  };

  useEffect(() => {
    if (chartConfig.xColumn && (chartConfig.yColumn || chartConfig.chartType === 'pie')) {
      generateChart();
    }
  }, [chartConfig]);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 animate-spin text-purple-600 mx-auto mb-4" />
          <p className="text-gray-600">Loading analytics...</p>
        </div>
      </div>
    );
  }

  const numericColumns = eda?.numeric_columns || [];
  const categoricalColumns = eda?.categorical_columns || [];
  const allColumns = [...numericColumns, ...categoricalColumns];

  return (
    <div className="min-h-screen" style={{ background: 'linear-gradient(135deg, #f5f7fa 0%, #e9ecef 100%)' }}>
      <Navbar />
      
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="mb-8">
          <h1 className="text-4xl font-bold mb-2" style={{ fontFamily: 'Space Grotesk' }} data-testid="analytics-title">
            <span className="gradient-text">Analytics Dashboard</span>
          </h1>
          <p className="text-lg text-gray-600">Exploratory data analysis and visualizations</p>
        </div>

        <Tabs defaultValue="overview" className="space-y-6">
          <TabsList className="bg-white p-1 shadow-md">
            <TabsTrigger value="overview" data-testid="overview-tab">Overview</TabsTrigger>
            <TabsTrigger value="charts" data-testid="charts-tab">Interactive Charts</TabsTrigger>
            <TabsTrigger value="insights" data-testid="insights-tab">AI Insights</TabsTrigger>
          </TabsList>

          {/* Overview Tab */}
          <TabsContent value="overview" className="space-y-6">
            {/* Summary Statistics */}
            <Card className="border-0 shadow-lg">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <BarChart3 className="w-5 h-5" />
                  Summary Statistics
                </CardTitle>
                <CardDescription>Key statistical measures for numeric columns</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="border-b">
                        <th className="text-left py-3 px-4 font-semibold">Column</th>
                        <th className="text-right py-3 px-4 font-semibold">Mean</th>
                        <th className="text-right py-3 px-4 font-semibold">Median</th>
                        <th className="text-right py-3 px-4 font-semibold">Std Dev</th>
                        <th className="text-right py-3 px-4 font-semibold">Min</th>
                        <th className="text-right py-3 px-4 font-semibold">Max</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(eda?.summary_stats || {}).map(([col, stats]) => (
                        <tr key={col} className="border-b hover:bg-gray-50" data-testid={`stats-row-${col}`}>
                          <td className="py-3 px-4 font-medium">{col}</td>
                          <td className="text-right py-3 px-4">{stats.mean.toFixed(2)}</td>
                          <td className="text-right py-3 px-4">{stats.median.toFixed(2)}</td>
                          <td className="text-right py-3 px-4">{stats.std.toFixed(2)}</td>
                          <td className="text-right py-3 px-4">{stats.min.toFixed(2)}</td>
                          <td className="text-right py-3 px-4">{stats.max.toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>

            {/* Data Quality */}
            <Card className="border-0 shadow-lg">
              <CardHeader>
                <CardTitle>Data Quality</CardTitle>
                <CardDescription>Missing values and column types</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div>
                    <h3 className="font-semibold mb-4">Missing Values</h3>
                    <div className="space-y-2">
                      {Object.entries(eda?.missing_values || {})
                        .filter(([_, count]) => count > 0)
                        .map(([col, count]) => (
                          <div key={col} className="flex justify-between items-center p-3 bg-red-50 rounded-lg">
                            <span className="font-medium">{col}</span>
                            <Badge variant="destructive">{count} missing</Badge>
                          </div>
                        ))}
                      {Object.values(eda?.missing_values || {}).every(v => v === 0) && (
                        <p className="text-green-600 font-medium">No missing values found!</p>
                      )}
                    </div>
                  </div>
                  
                  <div>
                    <h3 className="font-semibold mb-4">Column Types</h3>
                    <div className="space-y-2">
                      <div className="p-4 bg-blue-50 rounded-lg">
                        <p className="text-sm text-gray-600 mb-1">Numeric Columns</p>
                        <p className="text-2xl font-bold text-blue-600">{numericColumns.length}</p>
                      </div>
                      <div className="p-4 bg-purple-50 rounded-lg">
                        <p className="text-sm text-gray-600 mb-1">Categorical Columns</p>
                        <p className="text-2xl font-bold text-purple-600">{categoricalColumns.length}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Correlation Matrix */}
            {Object.keys(eda?.correlations || {}).length > 0 && (
              <Card className="border-0 shadow-lg">
                <CardHeader>
                  <CardTitle>Correlation Matrix</CardTitle>
                  <CardDescription>High correlations between numeric columns</CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="space-y-2">
                    {Object.entries(eda.correlations).map(([col1, correlations]) => 
                      Object.entries(correlations)
                        .filter(([col2, value]) => col1 < col2 && Math.abs(value) > 0.5)
                        .map(([col2, value]) => (
                          <div key={`${col1}-${col2}`} className="flex items-center justify-between p-3 bg-gray-50 rounded-lg">
                            <span className="font-medium">{col1} ↔ {col2}</span>
                            <Badge variant={Math.abs(value) > 0.7 ? 'default' : 'secondary'}>
                              {value.toFixed(2)}
                            </Badge>
                          </div>
                        ))
                    )}
                  </div>
                </CardContent>
              </Card>
            )}
          </TabsContent>

          {/* Charts Tab */}
          <TabsContent value="charts" className="space-y-6">
            <Card className="border-0 shadow-lg">
              <CardHeader>
                <CardTitle>Chart Configuration</CardTitle>
                <CardDescription>Create custom visualizations</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="space-y-2">
                    <label className="text-sm font-medium">Chart Type</label>
                    <Select
                      value={chartConfig.chartType}
                      onValueChange={(value) => setChartConfig({ ...chartConfig, chartType: value })}
                    >
                      <SelectTrigger data-testid="chart-type-select">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="bar">Bar Chart</SelectItem>
                        <SelectItem value="line">Line Chart</SelectItem>
                        <SelectItem value="scatter">Scatter Plot</SelectItem>
                        <SelectItem value="pie">Pie Chart</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-2">
                    <label className="text-sm font-medium">X Column</label>
                    <Select
                      value={chartConfig.xColumn}
                      onValueChange={(value) => setChartConfig({ ...chartConfig, xColumn: value })}
                    >
                      <SelectTrigger data-testid="x-column-select">
                        <SelectValue placeholder="Select column" />
                      </SelectTrigger>
                      <SelectContent>
                        {allColumns.map(col => (
                          <SelectItem key={col} value={col}>{col}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  {chartConfig.chartType !== 'pie' && (
                    <div className="space-y-2">
                      <label className="text-sm font-medium">Y Column</label>
                      <Select
                        value={chartConfig.yColumn}
                        onValueChange={(value) => setChartConfig({ ...chartConfig, yColumn: value })}
                      >
                        <SelectTrigger data-testid="y-column-select">
                          <SelectValue placeholder="Select column" />
                        </SelectTrigger>
                        <SelectContent>
                          {numericColumns.map(col => (
                            <SelectItem key={col} value={col}>{col}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>

            {chartData && (
              <Card className="border-0 shadow-lg">
                <CardHeader>
                  <CardTitle>{chartConfig.chartType.charAt(0).toUpperCase() + chartConfig.chartType.slice(1)} Chart</CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={400}>
                    {chartConfig.chartType === 'bar' && chartData.type === 'bar' && (
                      <BarChart data={chartData.x.map((val, idx) => ({ name: val, value: chartData.y[idx] }))}>
                        <CartesianGrid strokeDasharray="3 3" />
                        <XAxis dataKey="name" />
                        <YAxis />
                        <Tooltip />
                        <Legend />
                        <Bar dataKey="value" fill="#667eea" />
                      </BarChart>
                    )}
                    {chartConfig.chartType === 'line' && (
                      <LineChart data={chartData.x.map((val, idx) => ({ name: val, value: chartData.y[idx] }))}>
                        <CartesianGrid strokeDasharray="3 3" />
                        <XAxis dataKey="name" />
                        <YAxis />
                        <Tooltip />
                        <Legend />
                        <Line type="monotone" dataKey="value" stroke="#667eea" strokeWidth={2} />
                      </LineChart>
                    )}
                    {chartConfig.chartType === 'scatter' && (
                      <ScatterChart data={chartData.x.map((val, idx) => ({ x: val, y: chartData.y[idx] }))}>
                        <CartesianGrid strokeDasharray="3 3" />
                        <XAxis dataKey="x" name={chartConfig.xColumn} />
                        <YAxis dataKey="y" name={chartConfig.yColumn} />
                        <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                        <Legend />
                        <Scatter name="Data" data={chartData.x.map((val, idx) => ({ x: val, y: chartData.y[idx] }))} fill="#667eea" />
                      </ScatterChart>
                    )}
                    {chartConfig.chartType === 'pie' && chartData.type === 'pie' && (
                      <PieChart>
                        <Pie
                          data={chartData.labels.map((label, idx) => ({ name: label, value: chartData.values[idx] }))}
                          cx="50%"
                          cy="50%"
                          labelLine={false}
                          label={(entry) => entry.name}
                          outerRadius={150}
                          fill="#8884d8"
                          dataKey="value"
                        >
                          {chartData.labels.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip />
                        <Legend />
                      </PieChart>
                    )}
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            )}
          </TabsContent>

          {/* AI Insights Tab */}
          <TabsContent value="insights">
            <Card className="border-0 shadow-lg">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Sparkles className="w-5 h-5 text-purple-600" />
                  AI-Powered Insights
                </CardTitle>
                <CardDescription>
                  Intelligent analysis powered by Gemini 2.5 Pro
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {!insights ? (
                  <div className="text-center py-12">
                    <Sparkles className="w-16 h-16 text-purple-400 mx-auto mb-4" />
                    <h3 className="text-xl font-semibold mb-2">Generate AI Insights</h3>
                    <p className="text-gray-600 mb-6">
                      Get intelligent recommendations and analysis of your data
                    </p>
                    <Button
                      onClick={generateInsights}
                      disabled={generatingInsights}
                      size="lg"
                      style={{ background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' }}
                      data-testid="generate-insights-button"
                    >
                      {generatingInsights ? (
                        <>
                          <Loader2 className="w-5 h-5 mr-2 animate-spin" />
                          Generating...
                        </>
                      ) : (
                        <>
                          <Sparkles className="w-5 h-5 mr-2" />
                          Generate Insights
                        </>
                      )}
                    </Button>
                  </div>
                ) : (
                  <div>
                    <div className="prose max-w-none">
                      <div className="bg-gradient-to-br from-purple-50 to-blue-50 p-6 rounded-lg whitespace-pre-wrap" data-testid="insights-content">
                        {insights}
                      </div>
                    </div>
                    <div className="mt-4 flex justify-end">
                      <Button
                        onClick={generateInsights}
                        disabled={generatingInsights}
                        variant="outline"
                        data-testid="regenerate-insights-button"
                      >
                        {generatingInsights ? 'Regenerating...' : 'Regenerate Insights'}
                      </Button>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
};

export default Analytics;
