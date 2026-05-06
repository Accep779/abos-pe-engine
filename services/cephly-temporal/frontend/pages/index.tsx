import React from 'react';
import { AppShell } from '@/components/layout/AppShell';
import { 
  TrendingUp, 
  ArrowUpRight, 
  ArrowDownRight, 
  Zap,
  Activity,
  DollarSign,
  Package,
  Layers
} from 'lucide-react';

import { useLayout } from '@/lib/context/LayoutContext';
import { useAuth } from '@/lib/context/MerchantContext';
import api from '@/lib/api';

export default function DashboardPage() {
  const { setAgentStreamOpen } = useLayout();
  const { merchantId } = useAuth();
  const [summary, setSummary] = React.useState<any>(null);
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    if (!merchantId) return;
    
    const fetchSummary = async () => {
      try {
        const res = await api.get('/merchants/me/dashboard/summary');
        setSummary(res.data);
      } catch (err) {
        console.error('Failed to fetch dashboard summary:', err);
      } finally {
        setLoading(false);
      }
    };
    
    fetchSummary();
  }, [merchantId]);

  return (
    <AppShell title="Command Center">
       <div className="flex flex-col gap-8">
          {/* HEADER SECTION */}
          <div className="flex justify-between items-end">
             <div>
                <h1 className="text-4xl font-extrabold tracking-tight mb-2">Command Center</h1>
                <p className="text-slate-400 font-medium">System Intelligence Snapshot for <span className="text-white italic">"Alpha Store"</span></p>
             </div>
             <div className="flex gap-3">
                <button 
                  onClick={() => setAgentStreamOpen(true)}
                  className="px-6 py-2.5 bg-slate-800/50 hover:bg-slate-800 rounded-xl border border-slate-700/50 text-sm font-bold tracking-wide transition-all active:scale-95 flex items-center gap-2"
                >
                   <Activity className="w-4 h-4 text-indigo-400" />
                   View Neural Stream
                </button>
                <button className="px-6 py-2.5 bg-indigo-600 hover:bg-indigo-500 rounded-xl shadow-lg shadow-indigo-600/20 text-sm font-bold tracking-wide transition-all active:scale-95">
                   Deploy Campaign
                </button>
             </div>
          </div>

          {/* KPI GRID */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
             <KPICard 
               label="Recovered Revenue" 
               value="$128,402.50" 
               change="+12.4%" 
               trend="up" 
               icon={DollarSign}
               color="indigo"
             />
             <KPICard 
               label="Inventory Velocity" 
               value="4.8x" 
               change="+0.6" 
               trend="up" 
               icon={TrendingUp}
               color="emerald"
             />
             <KPICard 
               label="Stagnant Stock" 
               value="312 Units" 
               change="-45" 
               trend="down" 
               icon={Package}
               color="pink"
             />
             <KPICard 
               label="ROI Multiplier" 
               value="18.2x" 
               change="+2.1" 
               trend="up" 
               icon={Zap}
               color="amber"
             />
          </div>

          {/* CONTENT GRID */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
             {/* MAIN CHART AREA - NOW FULL WIDTH */}
             <div className="lg:col-span-3 space-y-8">
                <div className="bg-[hsl(var(--bg-panel))] backdrop-blur-[var(--backdrop-blur)] border border-[hsl(var(--border-panel))] rounded-[32px] p-8 min-h-[400px]">
                   <div className="flex items-center justify-between mb-8">
                      <div className="flex items-center gap-3">
                         <div className="w-10 h-10 rounded-xl bg-indigo-500/10 flex items-center justify-center border border-indigo-500/20">
                            <Activity className="w-5 h-5 text-indigo-400" />
                         </div>
                         <div>
                            <p className="text-sm font-bold text-white tracking-wide">Performance Trajectory</p>
                            <p className="text-[11px] text-slate-500 font-medium">Revenue recovery vs Strategy Deployment</p>
                         </div>
                      </div>
                      <div className="flex gap-2">
                         {['7D', '30D', '90D', 'ALL'].map((p) => (
                           <button key={p} className={`px-4 py-1.5 rounded-lg text-[10px] font-bold transition-all ${p === '30D' ? 'bg-indigo-500 text-white' : 'text-slate-500 hover:text-white hover:bg-slate-800'}`}>
                              {p}
                           </button>
                         ))}
                      </div>
                   </div>
                   
                   {/* Placeholder for Chart */}
                   <div className="w-full h-64 bg-gradient-to-t from-indigo-500/5 to-transparent rounded-2xl border border-dashed border-slate-800 flex items-center justify-center text-slate-600 italic text-sm font-mono">
                      [ Interactive Neural Chart Data Placeholder ]
                   </div>
                </div>

                <div className="bg-[hsl(var(--bg-panel))] backdrop-blur-[var(--backdrop-blur)] border border-[hsl(var(--border-panel))] rounded-[32px] p-8">
                   <h2 className="text-xl font-bold mb-6 flex items-center gap-2">
                      <Layers className="w-5 h-5 text-pink-500" />
                      Active Strategies
                   </h2>
                   <div className="space-y-4">
                      <StrategyRow name="Shadow Inventory Clearance" status="Active" performance="92%" />
                      <StrategyRow name="Dynamic Bundle Matching" status="Paused" performance="78%" />
                      <StrategyRow name="Abandoned Cart Reactivation" status="Active" performance="88%" />
                   </div>
                </div>
             </div>
          </div>
       </div>
    </AppShell>
  );
}

function KPICard({ label, value, change, trend, icon: Icon, color }: any) {
  const colors: any = {
    indigo: 'from-indigo-500/10 to-transparent border-indigo-500/20 text-indigo-400',
    emerald: 'from-emerald-500/10 to-transparent border-emerald-500/20 text-emerald-400',
    pink: 'from-pink-500/10 to-transparent border-pink-500/20 text-pink-400',
    amber: 'from-amber-500/10 to-transparent border-amber-500/20 text-amber-400',
  };

  return (
    <div className={`bg-slate-900/40 backdrop-blur-xl border border-slate-800/60 p-6 rounded-[24px] group hover:border-slate-700 transition-all cursor-default relative overflow-hidden`}>
       <div className={`absolute top-0 right-0 w-32 h-32 bg-gradient-to-br ${colors[color]} blur-3xl opacity-20 -mr-16 -mt-16 group-hover:opacity-40 transition-opacity`} />
       <div className="flex justify-between items-start relative z-10 mb-4">
          <div className="p-3 rounded-2xl bg-slate-800/50 border border-slate-700/50 group-hover:border-slate-600 transition-colors">
             <Icon className="w-5 h-5 text-slate-300" />
          </div>
          <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-800/50 border border-slate-700/50 text-[10px] font-black tracking-wide ${trend === 'up' ? 'text-emerald-400' : 'text-pink-400'}`}>
             {trend === 'up' ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
             {change}
          </div>
       </div>
       <div className="relative z-10">
          <p className="text-xs font-bold text-slate-500 uppercase tracking-widest mb-1">{label}</p>
          <p className="text-2xl font-black text-white">{value}</p>
       </div>
    </div>
  );
}

function StrategyRow({ name, status, performance }: any) {
  return (
    <div className="flex items-center justify-between p-4 bg-slate-950/40 border border-slate-800/50 rounded-2xl hover:bg-slate-900/50 transition-all cursor-pointer group">
       <div className="flex items-center gap-4">
          <div className={`w-2 h-2 rounded-full ${status === 'Active' ? 'bg-emerald-500' : 'bg-amber-500 shadow-none animate-pulse'}`} />
          <span className="text-sm font-bold tracking-tight text-slate-200 group-hover:text-white">{name}</span>
       </div>
       <div className="flex items-center gap-6">
          <div className="text-right">
             <p className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">Efficiency</p>
             <p className="text-sm font-black text-white">{performance}</p>
          </div>
          <ArrowUpRight className="w-4 h-4 text-slate-600 group-hover:text-indigo-400 transition-colors" />
       </div>
    </div>
  );
}

function ThoughtPreview({ agent, content, time }: any) {
  return (
    <div className="relative pl-6 border-l border-slate-800 group cursor-default">
       <div className="absolute -left-[5px] top-1 w-2.5 h-2.5 rounded-full bg-slate-800 border-2 border-[#0B0E14] group-hover:bg-indigo-500 transition-colors" />
       <div className="flex justify-between items-center mb-1">
          <span className="text-[10px] font-black uppercase text-indigo-400 tracking-wider">Agent {agent}</span>
          <span className="text-[10px] text-slate-600 font-medium">{time}</span>
       </div>
       <p className="text-xs text-slate-400 leading-relaxed font-medium line-clamp-2 italic">"{content}"</p>
    </div>
  );
}
