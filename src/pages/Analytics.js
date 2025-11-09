import React, { useState, useEffect, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Sparkles, BarChart3, TrendingUp, Download, ArrowLeft } from 'lucide-react';
import html2canvas from 'html2canvas';
import jsPDF from 'jspdf';
import {
  ResponsiveContainer,
  BarChart as ReBarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ScatterChart,
  Scatter,
  Legend,
  AreaChart,
  Area,
  LineChart,
  Line,
  PieChart,
  Pie,
  Cell
} from 'recharts';
import { toast } from 'sonner';
import Navbar from '@/components/Navbar';

const DEFAULT_PALETTE = ['#3b82f6','#10b981','#fb7185','#f59e0b','#8b5cf6','#06b6d4'];

// Simple CSV parser (note: does not handle quoted commas; consider PapaParse for production)
function parseCSV(text) {
  const lines = String(text || '').split('\n').filter(l => l.trim() !== '');
  if (lines.length === 0) return { headers: [], rows: [] };
  const headers = lines[0].split(',').map(h => h.trim());
  const rows = lines.slice(1).map(line => {
    const values = line.split(',');
    const obj = {};
    headers.forEach((h, i) => {
      obj[h] = values[i] === undefined ? '' : values[i].trim();
    });
    return obj;
  });
  return { headers, rows };
}

function isNumericArray(arr) {
  return arr.every(v => v !== '' && !isNaN(Number(v)));
}

function computeNumericStats(values) {
  const nums = values.map(Number).sort((a,b)=>a-b);
  const n = nums.length;
  if (n === 0) return null;
  const sum = nums.reduce((s,x)=>s+x,0);
  const mean = sum / n;
  const median = n % 2 === 1 ? nums[(n-1)/2] : (nums[n/2 -1] + nums[n/2]) / 2;
  const min = nums[0];
  const max = nums[n-1];
  const variance = nums.reduce((s,x)=>s + Math.pow(x - mean,2),0)/n;
  const stddev = Math.sqrt(variance);
  return { mean, median, stddev, min, max };
}

function detectColumnTypes(headers, rows) {
  const types = {};
  headers.forEach(h => {
    const vals = rows.map(r => (r[h] === undefined ? '' : r[h]));
    if (vals.length === 0) types[h] = 'unknown';
    else if (isNumericArray(vals.filter(v=>v!==''))) types[h] = 'numeric';
    else types[h] = 'categorical';
  });
  return types;
}

function computeMissingValues(headers, rows) {
  const missing = {};
  headers.forEach(h => {
    const cnt = rows.reduce((s,r)=> s + (r[h] === '' || r[h] === undefined ? 1 : 0), 0);
    missing[h] = cnt;
  });
  return missing;
}

function recommendChartsLocal(headers, types) {
  const numeric = headers.filter(h => types[h] === 'numeric');
  const categorical = headers.filter(h => types[h] === 'categorical');
  const recs = [];

  // Basic charts for numeric data
  numeric.forEach(col => {
    recs.push({type: 'histogram', column: col, title: `Histogram of ${col}`});
    recs.push({type: 'line', column: col, title: `Trend of ${col}`});
    recs.push({type: 'area', column: col, title: `Area Chart of ${col}`});
  });

  // Charts requiring multiple numeric columns
  if (numeric.length >= 2) {
    recs.push({type: 'scatter', columns: numeric.slice(0,2), title: `Scatter Plot (${numeric[0]} vs ${numeric[1]})`});
    recs.push({type: 'bubble', columns: numeric.slice(0,3), title: `Bubble Chart (${numeric[0]} vs ${numeric[1]})`});
    recs.push({type: 'comboLineBar', columns: numeric.slice(0,2), title: `Line & Bar Combo (${numeric[0]}, ${numeric[1]})`});
  }

  // Charts for categorical data
  categorical.forEach(col => {
    recs.push({type: 'bar', column: col, title: `Bar Chart of ${col}`});
    recs.push({type: 'pie', column: col, title: `Pie Chart for ${col}`});
    recs.push({type: 'donut', column: col, title: `Donut Chart for ${col}`});
    recs.push({type: 'treemap', column: col, title: `Treemap of ${col}`});
  });

  // Add KPI cards for numeric columns
  numeric.forEach(col => {
    recs.push({type: 'kpi', column: col, title: `KPI - ${col}`});
  });

  return recs;
}

const Analytics = () => {
  const { datasetId } = useParams();
  const navigate = useNavigate();
  const [dataset, setDataset] = useState(null);
  const [loading, setLoading] = useState(true);
  const [insights, setInsights] = useState(null);
  const [activeTab, setActiveTab] = useState('overview');
  const [recs, setRecs] = useState([]);
  const [recsLoading, setRecsLoading] = useState(false);
  const [recsError, setRecsError] = useState(null);
  const [dashboardTitle, setDashboardTitle] = useState('');
  const [palette, setPalette] = useState(DEFAULT_PALETTE);
  const exportRef = useRef(null);
  const overviewRef = useRef(null);

  useEffect(() => {
    if (datasetId) {
      fetchDataset();
    }
  }, [datasetId]);

  useEffect(() => {
    if (dataset) {
      fetchInsights();
    }
  }, [dataset]);

  useEffect(() => {
    if (activeTab === 'visualizations' && dataset) {
      fetchRecommendations();
    }
  }, [activeTab, dataset]);

  const fetchDataset = async () => {
    try {
      // First check if it's a local file
      const localFiles = JSON.parse(localStorage.getItem('uploadedFiles') || '[]');
      const localFile = localFiles.find(f => f.id === datasetId);

      if (localFile) {
        // Use local file data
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
          // Decode base64 content
          const content = atob(fileData.content);
          setDataset({
            id: fileData.id,
            name: fileData.filename,
            rows_count: fileData.rows || 0,
            columns_count: fileData.columns || 0,
            content: content,
            cleaning_info: fileData.cleaning_info || {}
          });
        } else {
          toast.error('Dataset not found');
        }
      }
    } catch (err) {
      console.error(err);
      toast.error('Failed to load dataset');
    } finally {
      setLoading(false);
    }
  };

  const fetchInsights = async () => {
    try {
      const bodyPayload = { datasetId };
      if (dataset && dataset.content) bodyPayload.content = dataset.content;
      const response = await fetch(`http://localhost:8000/generate-insights`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(bodyPayload)
      });
      if (response.ok) {
        const data = await response.json();
        if (Array.isArray(data)) setInsights({ insights: data, total: data.length });
        else if (data && data.insights) setInsights(data);
        else setInsights({ insights: [data], total: 1 });
      }
    } catch (error) {
      console.warn('insights fetch failed', error);
    }
  };

  const fetchRecommendations = async () => {
    if (!dataset || !dataset.content) {
      setRecs([]);
      return;
    }
    setRecsLoading(true);
    setRecsError(null);
    try {
      const { headers, rows } = parseCSV(dataset.content);
      const bodyPayload = { datasetId: dataset.id };
      if (dataset && dataset.content) bodyPayload.content = dataset.content;
      const resp = await fetch('http://localhost:8001/generate-visualizations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(bodyPayload)
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data.dashboardTitle) setDashboardTitle(data.dashboardTitle);
        if (data.palette) setPalette(data.palette);
        if (data && data.recommendations && data.recommendations.length) {
          setRecs(data.recommendations);
        } else {
          setRecs(recommendChartsLocal(headers, detectColumnTypes(headers, rows)));
          if (!data || !data.dashboardTitle) setDashboardTitle(`${dataset.name} Dashboard`);
        }
      } else {
        setRecs(recommendChartsLocal(headers, detectColumnTypes(headers, rows)));
        setDashboardTitle(`${dataset.name} Dashboard`);
      }
    } catch (e) {
      const { headers, rows } = parseCSV(dataset.content || '');
      setRecs(recommendChartsLocal(headers, detectColumnTypes(headers, rows)));
      setDashboardTitle(`${dataset.name} Dashboard`);
    } finally {
      setRecsLoading(false);
    }
  };

  const renderChartForRec = (rec, idx) => {
    if (!dataset || !dataset.content) return null;
    const { headers, rows } = parseCSV(dataset.content);
    const color = palette[idx % palette.length];
    
    // Helper function to get formatted values for a column
    const getColumnValues = (col, numeric = true) => {
      if (numeric) {
        return rows.map(r => Number(r[col])).filter(v => !isNaN(v));
      }
      return rows.map(r => r[col] || 'N/A');
    };

    // Helper function to get category counts
    const getCategoryCounts = (col) => {
      const counts = {};
      rows.forEach(r => {
        const val = r[col] ?? 'Unknown';
        counts[val] = (counts[val] || 0) + 1;
      });
      return Object.entries(counts)
        .map(([name, value]) => ({ name, value }))
        .sort((a, b) => b.value - a.value)
        .slice(0, 10); // Top 10 categories
    };

    if (rec.type === 'kpi') {
      const values = getColumnValues(rec.column);
      const avg = values.reduce((a, b) => a + b, 0) / values.length;
      const max = Math.max(...values);
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <div className="text-3xl font-bold text-blue-600">{avg.toFixed(1)}</div>
          <div className="text-sm text-gray-500">Max: {max.toFixed(1)}</div>
        </div>
      );
    }

    if (rec.type === 'histogram' && rec.column) {
      const vals = rows.map(r => Number(r[rec.column])).filter(v => !isNaN(v));
      if (vals.length === 0) return <div key={idx} className="text-sm text-gray-500">No numeric data for {rec.column}</div>;
      const bins = 10;
      const min = Math.min(...vals);
      const max = Math.max(...vals);
      const size = (max - min) / bins || 1;
      const counts = Array.from({length: bins}, (_,i)=>({ bin: `${(min + i*size).toFixed(2)}-${(min + (i+1)*size).toFixed(2)}`, count: 0 }));
      vals.forEach(v => { const i = Math.min(bins-1, Math.floor((v - min) / size)); counts[i].count += 1; });
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={200}>
            <ReBarChart data={counts}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="bin" tick={{fontSize:10}} />
              <YAxis />
              <Tooltip />
              <Bar dataKey="count" fill={color} />
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'line' && rec.column) {
      const pts = rows.map((r,i) => ({ x: i, y: Number(r[rec.column]) })).filter(p => !isNaN(p.y));
      if (pts.length === 0) return <div key={idx} className="text-sm text-gray-500">No numeric data for {rec.column}</div>;
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={pts}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="x" />
              <YAxis />
              <Tooltip />
              <Line type="monotone" dataKey="y" stroke={color} strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'area' && rec.column) {
      const pts = rows.map((r,i) => ({ x: i, y: Number(r[rec.column]) })).filter(p => !isNaN(p.y));
      if (pts.length === 0) return <div key={idx} className="text-sm text-gray-500">No numeric data for {rec.column}</div>;
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={220}>
            <AreaChart data={pts}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="x" />
              <YAxis />
              <Tooltip />
              <Area type="monotone" dataKey="y" stroke={color} fill={color} fillOpacity={0.2} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'scatter' && rec.columns && rec.columns.length >= 2) {
      const [xk, yk] = rec.columns;
      const pts = rows.map(r => ({ x: Number(r[xk]), y: Number(r[yk]) })).filter(p => !isNaN(p.x) && !isNaN(p.y));
      if (pts.length === 0) return <div key={idx} className="text-sm text-gray-500">No numeric data for scatter ({rec.columns.join(',')})</div>;
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={250}>
            <ScatterChart>
              <CartesianGrid />
              <XAxis type="number" dataKey="x" name={xk} />
              <YAxis type="number" dataKey="y" name={yk} />
              <Tooltip cursor={{ strokeDasharray: '3 3' }} />
              <Scatter data={pts} fill={color} />
            </ScatterChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'pie' && rec.column) {
      const counts = {};
      rows.forEach(r => { const k = r[rec.column] ?? 'Unknown'; counts[k] = (counts[k]||0)+1; });
      const data = Object.entries(counts).slice(0,8).map(([k,v])=>({name:k, value:v}));
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={220}>
            <PieChart>
              <Pie data={data} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80}>
                {data.map((entry, i) => <Cell key={`cell-${i}`} fill={palette[i % palette.length]} />)}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'stackedBar' && rec.category && rec.series && rec.value) {
      const map = {};
      rows.forEach(r => {
        const cat = r[rec.category] ?? 'Unknown';
        const s = r[rec.series[0]] ?? 'Series';
        const v = Number(r[rec.value]) || 0;
        map[cat] = map[cat] || {};
        map[cat][s] = (map[cat][s] || 0) + v;
      });
      const seriesKeys = Array.from(new Set(rows.map(r=>r[rec.series[0]] || ''))).slice(0,5);
      const data = Object.entries(map).map(([k,v]) => {
        const obj = { category: k };
        seriesKeys.forEach(sk => { obj[sk] = v[sk] || 0; });
        return obj;
      });
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={240}>
            <ReBarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="category" />
              <YAxis />
              <Tooltip />
              {seriesKeys.map((sk,i)=>(<Bar key={sk} dataKey={sk} stackId="a" fill={palette[i%palette.length]} />))}
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'clusteredBar' && rec.column) {
      const data = getCategoryCounts(rec.column);
      const series = ['value', 'value2'].map(key => ({
        name: `Series ${key}`,
        data: data.map(d => ({ category: d.name, [key]: d.value }))
      }));
      
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={300}>
            <ReBarChart data={series[0].data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="category" />
              <YAxis />
              <Tooltip />
              <Legend />
              {series.map((s, i) => (
                <Bar key={i} dataKey={s.name} fill={palette[i % palette.length]} />
              ))}
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    // Simple single-column bar chart (backend may use type: 'bar' with subtype 'simple')
    // Horizontal bar chart (top-N) sent by backend as subtype 'horizontal'
    if (rec.type === 'bar' && rec.subtype === 'horizontal' && rec.column) {
      // Prefer backend-provided data, otherwise compute counts locally and keep top 5
      const raw = Array.isArray(rec.data) && rec.data.length ? rec.data : getCategoryCounts(rec.column).slice(0,5).map(d => ({ category: d.name, value: d.value }));
      const data = raw.map(d => ({ name: d.category || d.name || d[Object.keys(d)[0]], value: d.count !== undefined ? d.count : d.value || 0 }));
      if (data.length === 0 || data.every(d => !d.value)) return <div key={idx} className="text-sm text-gray-500">No data for {rec.title}</div>;
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={220}>
            <ReBarChart layout="vertical" data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis type="number" dataKey="value" />
              <YAxis type="category" dataKey="name" width={150} />
              <Tooltip />
              <Bar dataKey="value" fill={palette[idx % palette.length]} />
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'bar' && rec.column && (!rec.subtype || rec.subtype === 'simple')) {
      const data = getCategoryCounts(rec.column);
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={280}>
            <ReBarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" tick={{fontSize:10}} />
              <YAxis />
              <Tooltip />
              <Bar dataKey="value" fill={palette[idx % palette.length]} />
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    // Grouped bar chart coming as type 'bar' with subtype 'grouped' (or backend might send data)
    if (rec.type === 'bar' && rec.subtype === 'grouped' && rec.columns && rec.columns.length >= 2) {
      // expect columns: [categoryColumn, numericColumn] and data maybe in rec.data
      let plotData = [];
      if (rec.data && Array.isArray(rec.data)) {
        // rec.data expected to be [{category: X, value: Y, count: N}, ...]
  plotData = rec.data.map(r => ({ category: r.category || r.categoryName || r[Object.keys(r)[0]], value: (r.value !== undefined ? r.value : (r.count !== undefined ? r.count : r[Object.keys(r)[1]])) }));
      } else {
        // Derive from local dataset
        const counts = {};
        const { headers, rows } = parseCSV(dataset.content);
        rows.forEach(r => {
          const cat = r[rec.columns[0]] || 'Unknown';
          counts[cat] = counts[cat] || 0;
          counts[cat] += Number(r[rec.columns[1]] || 0);
        });
        plotData = Object.entries(counts).map(([category, value]) => ({ category, value }));
      }
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={300}>
            <ReBarChart data={plotData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="category" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="value" fill={palette[idx % palette.length]} />
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'donut' && rec.column) {
      const data = getCategoryCounts(rec.column);
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={300}>
            <PieChart>
              <Pie
                data={data}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                innerRadius={60}
                outerRadius={80}
                label
              >
                {data.map((_, index) => (
                  <Cell key={index} fill={palette[index % palette.length]} />
                ))}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'heatmap' && rec.rows && rec.columns && rec.values) {
      const heatmapData = [];
      const rowValues = new Set(rows.map(r => r[rec.rows]));
      const colValues = new Set(rows.map(r => r[rec.columns]));
      
      rowValues.forEach(row => {
        colValues.forEach(col => {
          const matchingRows = rows.filter(r => r[rec.rows] === row && r[rec.columns] === col);
          const value = matchingRows.reduce((sum, r) => sum + Number(r[rec.values] || 0), 0);
          heatmapData.push({ row, col, value });
        });
      });

      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <div className="grid grid-cols-[auto,1fr] gap-2">
            <div></div>
            <div className="grid" style={{ 
              gridTemplateColumns: `repeat(${Array.from(colValues).length}, 1fr)` 
            }}>
              {Array.from(colValues).map(col => (
                <div key={col} className="p-2 text-xs text-center font-medium">{col}</div>
              ))}
            </div>
            {Array.from(rowValues).map(row => (
              <React.Fragment key={row}>
                <div className="p-2 text-xs font-medium">{row}</div>
                <div className="grid" style={{ 
                  gridTemplateColumns: `repeat(${Array.from(colValues).length}, 1fr)` 
                }}>
                  {Array.from(colValues).map(col => {
                    const cell = heatmapData.find(d => d.row === row && d.col === col);
                    const intensity = cell ? Math.min(cell.value / 100, 1) : 0;
                    return (
                      <div
                        key={col}
                        className="aspect-square rounded"
                        style={{ 
                          backgroundColor: `rgba(59, 130, 246, ${intensity})`,
                          transition: 'background-color 0.2s'
                        }}
                        title={`${row} - ${col}: ${cell?.value ?? 0}`}
                      />
                    );
                  })}
                </div>
              </React.Fragment>
            ))}
          </div>
        </div>
      );
    }

    if (rec.type === 'comboLineBar' && rec.columns && rec.columns.length >= 2) {
      const data = rows.map((r, i) => ({
        name: i,
        bar: Number(r[rec.columns[0]]) || 0,
        line: Number(r[rec.columns[1]]) || 0
      })).filter(d => !isNaN(d.bar) && !isNaN(d.line));

      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={300}>
            <ReBarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis yAxisId="left" />
              <YAxis yAxisId="right" orientation="right" />
              <Tooltip />
              <Legend />
              <Bar yAxisId="left" dataKey="bar" fill={palette[0]} />
              <Line yAxisId="right" type="monotone" dataKey="line" stroke={palette[1]} />
            </ReBarChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'bubble' && rec.columns && rec.columns.length >= 3) {
      const data = rows.map(r => ({
        x: Number(r[rec.columns[0]]) || 0,
        y: Number(r[rec.columns[1]]) || 0,
        z: Number(r[rec.columns[2]]) || 0,
      })).filter(d => !isNaN(d.x) && !isNaN(d.y) && !isNaN(d.z));

      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <ResponsiveContainer width="100%" height={300}>
            <ScatterChart>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis type="number" dataKey="x" name={rec.columns[0]} />
              <YAxis type="number" dataKey="y" name={rec.columns[1]} />
              <Tooltip cursor={{ strokeDasharray: '3 3' }} />
              <Scatter
                data={data}
                fill={color}
              >
                {data.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={palette[index % palette.length]}
                    r={Math.sqrt(entry.z) * 2} // Scale the radius based on z value
                  />
                ))}
              </Scatter>
            </ScatterChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (rec.type === 'treemap' && rec.column) {
      const data = getCategoryCounts(rec.column);
      return (
        <div key={idx} className="p-4 border rounded bg-white">
          <div className="mb-2 font-medium">{rec.title}</div>
          <div className="grid gap-1 p-2" style={{ 
            gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))',
            minHeight: '200px' 
          }}>
            {data.map((item, i) => {
              const size = (item.value / Math.max(...data.map(d => d.value))) * 100;
              return (
                <div
                  key={i}
                  className="rounded p-2 text-xs text-white"
                  style={{
                    backgroundColor: palette[i % palette.length],
                    fontSize: `${Math.max(8, Math.min(14, size/10))}px`,
                    aspectRatio: '1',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'center',
                    alignItems: 'center'
                  }}
                >
                  <div className="font-medium text-center">{item.name}</div>
                  <div>{item.value}</div>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    return <div key={idx} className="p-4 border rounded bg-white">Unsupported chart type: {rec.type}</div>;
  };

  if (loading) return (
    <div className="min-h-screen bg-gray-50"><Navbar /><div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">Loading...</div></div>
  );

  if (!dataset) return (
    <div className="min-h-screen bg-gray-50"><Navbar /><div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12"><Card><CardContent className="p-12">Dataset not found</CardContent></Card></div></div>
  );

  const exportToPDF = async () => {
    const elements = [overviewRef.current, exportRef.current].filter(Boolean);
    if (elements.length === 0) return;
    try {
      const pdf = new jsPDF('p', 'mm', 'a4');
      const imgWidth = 210;
      const pageHeight = 295;

      for (const element of elements) {
        const canvas = await html2canvas(element, {
          scale: 1,
          useCORS: true,
          allowTaint: true,
          backgroundColor: '#ffffff'
        });
        if (canvas.width === 0 || canvas.height === 0) {
          console.warn('Canvas is empty for element', element);
          continue;
        }
        const imgData = canvas.toDataURL('image/png');
        const imgHeight = (canvas.height * imgWidth) / canvas.width;
        let heightLeft = imgHeight;
        let position = 0;

        pdf.addImage(imgData, 'PNG', 0, position, imgWidth, imgHeight);
        heightLeft -= pageHeight;

        while (heightLeft >= 0) {
          position = heightLeft - imgHeight;
          pdf.addPage();
          pdf.addImage(imgData, 'PNG', 0, position, imgWidth, imgHeight);
          heightLeft -= pageHeight;
        }

        if (element !== elements[elements.length - 1]) {
          pdf.addPage();
        }
      }

      pdf.save(`${dashboardTitle || dataset.name}_full_report.pdf`);
      toast.success('Full report exported successfully');
    } catch (error) {
      console.error('Export failed', error);
      toast.error('Failed to export report');
    }
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="flex justify-between items-start mb-8">
          <div className="flex items-center gap-4">
            <Button variant="ghost" onClick={() => navigate('/datasets')}>
              <ArrowLeft className="w-4 h-4 mr-2" />
              Back to Datasets
            </Button>
            <div>
              <h1 className="text-3xl font-bold">{dashboardTitle || dataset.name}</h1>
              <p className="text-gray-600 mt-2">Analyzing your dataset with AI-powered insights</p>
            </div>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" onClick={exportToPDF}>
              <Download className="w-4 h-4 mr-2" />
              Export Report
            </Button>
            <Button variant="outline" onClick={async () => {
              try {
                const response = await fetch(`http://localhost:8001/download/${datasetId}`);
                if (response.ok) {
                  const blob = await response.blob();
                  const url = window.URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = `${dataset.name}_cleaned.csv`;
                  document.body.appendChild(a);
                  a.click();
                  window.URL.revokeObjectURL(url);
                  document.body.removeChild(a);
                  toast.success('Cleaned data downloaded successfully');
                } else {
                  toast.error('Failed to download cleaned data');
                }
              } catch (error) {
                console.error('Download failed', error);
                toast.error('Failed to download cleaned data');
              }
            }}>
              <Download className="w-4 h-4 mr-2" />
              Download Cleaned Data
            </Button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
          <Card><CardContent className="flex items-center justify-between p-6"><div><p className="text-sm font-medium text-gray-500">Rows</p><h3 className="text-2xl font-bold">{dataset.rows_count}</h3></div><BarChart3 className="w-8 h-8 text-blue-500"/></CardContent></Card>
          <Card><CardContent className="flex items-center justify-between p-6"><div><p className="text-sm font-medium text-gray-500">Columns</p><h3 className="text-2xl font-bold">{dataset.columns_count}</h3></div><TrendingUp className="w-8 h-8 text-purple-500"/></CardContent></Card>
          <Card><CardContent className="flex items-center justify-between p-6"><div><p className="text-sm font-medium text-gray-500">Insights</p><h3 className="text-2xl font-bold">{insights?.total || 0}</h3></div><Sparkles className="w-8 h-8 text-yellow-500"/></CardContent></Card>
        </div>

        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList className="mb-8"><TabsTrigger value="overview">Overview</TabsTrigger><TabsTrigger value="visualizations">Visualizations</TabsTrigger><TabsTrigger value="ai-insights">AI Insights</TabsTrigger></TabsList>

          <TabsContent value="overview">
            <Card>
              <CardHeader><CardTitle>Dataset Overview</CardTitle><CardDescription>Summary statistics and key information about your dataset</CardDescription></CardHeader>
              <CardContent>
                {dataset?.content ? (() => {
                  const { headers, rows } = parseCSV(dataset.content);
                  const types = detectColumnTypes(headers, rows);
                  const missing = computeMissingValues(headers, rows);
                  const numericStats = headers.reduce((acc,h)=>{ if (types[h]==='numeric'){ const vals=rows.map(r=>r[h]).filter(v=>v!==''); acc[h]=computeNumericStats(vals);} return acc; },{});
                  return (
                    <div>
                      <h4 className="text-lg font-medium mb-4">Summary Statistics</h4>
                      <div className="overflow-x-auto">
                        <table className="w-full text-left"><thead><tr className="text-sm text-gray-500 border-b"><th className="py-3">Column</th><th className="py-3">Mean</th><th className="py-3">Median</th><th className="py-3">Std Dev</th><th className="py-3">Min</th><th className="py-3">Max</th></tr></thead>
                        <tbody>
                          {Object.keys(numericStats).length===0? (<tr><td colSpan={6} className="py-6 text-gray-500">No numeric columns found</td></tr>) : Object.entries(numericStats).map(([col,s])=> (<tr key={col} className="border-b"><td className="py-3 font-medium">{col}</td><td className="py-3">{s?s.mean.toFixed(2):'-'}</td><td className="py-3">{s?s.median.toFixed(2):'-'}</td><td className="py-3">{s?s.stddev.toFixed(2):'-'}</td><td className="py-3">{s?s.min:'-'}</td><td className="py-3">{s?s.max:'-'}</td></tr>))}
                        </tbody></table>
                      </div>
                      <div className="mt-8 grid grid-cols-1 md:grid-cols-2 gap-6">
                        <Card><CardHeader><CardTitle>Data Quality</CardTitle><CardDescription>Missing values and column types</CardDescription></CardHeader><CardContent>
                          <div className="flex justify-between items-start"><div><h5 className="font-medium">Missing Values</h5>{Object.values(missing).every(v=>v===0)?(<p className="text-sm text-green-600 mt-2">No missing values found!</p>):(<ul className="mt-2 text-sm text-gray-600">{Object.entries(missing).map(([k,v])=> v>0 && (<li key={k}>{k}: {v} missing</li>))}</ul>)}</div>
                          <div className="w-1/2"><h5 className="font-medium">Column Types</h5><div className="mt-4 space-y-2"><div className="p-4 bg-blue-50 rounded">Numeric Columns: {Object.values(types).filter(t=>t==='numeric').length}</div><div className="p-4 bg-pink-50 rounded">Categorical Columns: {Object.values(types).filter(t=>t==='categorical').length}</div></div></div></div>
                        </CardContent></Card>

                        <Card><CardHeader><CardTitle>Quick Summary</CardTitle><CardDescription>High-level dataset information</CardDescription></CardHeader><CardContent><p className="text-sm">Columns: {headers.length}</p><p className="text-sm mt-2">Rows: {rows.length}</p><p className="text-sm mt-2">Generated with lightweight client-side analysis</p></CardContent></Card>
                      </div>
                    </div>
                  );
                })() : (<p className="text-gray-500">No CSV content available for this dataset.</p>)}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="visualizations">
            <Card>
              <CardHeader>
                <CardTitle>Visualizations</CardTitle>
                <CardDescription>Interactive charts and graphs to explore your data</CardDescription>
              </CardHeader>
              <CardContent>
                {dataset?.content ? (
                  <div>
                    <div className="flex items-center justify-between mb-4"><h4 className="font-medium">Recommended Charts</h4><div className="text-sm text-gray-500">Suggestions generated by backend or local heuristics</div></div>
                    {recsLoading ? (<div>Loading recommendations...</div>) : (
                      <div ref={exportRef} className="grid grid-cols-1 md:grid-cols-2 gap-4">{(recs && recs.length>0 ? recs : recommendChartsLocal(...(() => { const { headers, rows } = parseCSV(dataset.content); return [headers, detectColumnTypes(headers, rows)]; })())).map((r,idx)=> renderChartForRec(r, idx))}</div>
                    )}
                    {recsError && <div className="text-red-500 mt-3">{recsError}</div>}
                  </div>
                ) : (<p className="text-gray-500">No data to visualize</p>)}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="ai-insights">
            <Card>
              <CardHeader><CardTitle>AI-Powered Insights</CardTitle><CardDescription>Automatically generated insights and patterns from your data</CardDescription></CardHeader>
              <CardContent>
                <div>
                  <p className="text-sm text-gray-600 mb-4">Insights generated by AI (mocked). To integrate Google Gemini, add server-side call to Gemini API and replace this endpoint.</p>
                  {insights ? (
                    <div className="space-y-4">{insights.insights?.map((it,i)=> (<div key={i} className="p-4 bg-white border rounded"><div className="font-medium">{it.title}</div><div className="text-sm text-gray-600 mt-2">{it.text}</div></div>))}</div>
                  ) : (<p className="text-gray-500">No AI insights available yet. Click Generate Insights to call the server.</p>)}
                  <div className="mt-4"><Button onClick={async ()=>{
                    try {
                      const resp = await fetch('http://localhost:8001/generate-insights', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ datasetId }) });
                      if (resp.ok) {
                        const data = await resp.json();
                        if (Array.isArray(data)) setInsights({ insights: data, total: data.length });
                        else if (data && data.insights) setInsights(data);
                        else setInsights({ insights: [data], total: 1 });
                        toast.success('Insights generated');
                      } else {
                        toast.error('Failed to generate insights');
                      }
                    } catch (e) { console.error(e); toast.error('Network error'); }
                  }}>Generate Insights</Button></div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {/* Hidden overview for PDF export */}
        <div style={{ display: 'none' }} ref={overviewRef}>
          <Card>
            <CardHeader><CardTitle>Dataset Overview</CardTitle><CardDescription>Summary statistics and key information about your dataset</CardDescription></CardHeader>
            <CardContent>
              {dataset?.content ? (() => {
                const { headers, rows } = parseCSV(dataset.content);
                const types = detectColumnTypes(headers, rows);
                const missing = computeMissingValues(headers, rows);
                const numericStats = headers.reduce((acc,h)=>{ if (types[h]==='numeric'){ const vals=rows.map(r=>r[h]).filter(v=>v!==''); acc[h]=computeNumericStats(vals);} return acc; },{});
                return (
                  <div>
                    <h4 className="text-lg font-medium mb-4">Summary Statistics</h4>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left"><thead><tr className="text-sm text-gray-500 border-b"><th className="py-3">Column</th><th className="py-3">Mean</th><th className="py-3">Median</th><th className="py-3">Std Dev</th><th className="py-3">Min</th><th className="py-3">Max</th></tr></thead>
                        <tbody>
                          {Object.keys(numericStats).length===0? (<tr><td colSpan={6} className="py-6 text-gray-500">No numeric columns found</td></tr>) : Object.entries(numericStats).map(([col,s])=> (<tr key={col} className="border-b"><td className="py-3 font-medium">{col}</td><td className="py-3">{s?s.mean.toFixed(2):'-'}</td><td className="py-3">{s?s.median.toFixed(2):'-'}</td><td className="py-3">{s?s.stddev.toFixed(2):'-'}</td><td className="py-3">{s?s.min:'-'}</td><td className="py-3">{s?s.max:'-'}</td></tr>))}
                        </tbody></table>
                    </div>
                    <div className="mt-8 grid grid-cols-1 md:grid-cols-2 gap-6">
                      <Card><CardHeader><CardTitle>Data Quality</CardTitle><CardDescription>Missing values and column types</CardDescription></CardHeader><CardContent>
                        <div className="flex justify-between items-start"><div><h5 className="font-medium">Missing Values</h5>{Object.values(missing).every(v=>v===0)?(<p className="text-sm text-green-600 mt-2">No missing values found!</p>):(<ul className="mt-2 text-sm text-gray-600">{Object.entries(missing).map(([k,v])=> v>0 && (<li key={k}>{k}: {v} missing</li>))}</ul>)}</div>
                        <div className="w-1/2"><h5 className="font-medium">Column Types</h5><div className="mt-4 space-y-2"><div className="p-4 bg-blue-50 rounded">Numeric Columns: {Object.values(types).filter(t=>t==='numeric').length}</div><div className="p-4 bg-pink-50 rounded">Categorical Columns: {Object.values(types).filter(t=>t==='categorical').length}</div></div></div></div>
                      </CardContent></Card>
                      <Card><CardHeader><CardTitle>Quick Summary</CardTitle><CardDescription>High-level dataset information</CardDescription></CardHeader><CardContent><p className="text-sm">Columns: {headers.length}</p><p className="text-sm mt-2">Rows: {rows.length}</p><p className="text-sm mt-2">Generated with lightweight client-side analysis</p></CardContent></Card>
                    </div>
                  </div>
                );
              })() : (<p className="text-gray-500">No CSV content available for this dataset.</p>)}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
};

export default Analytics;