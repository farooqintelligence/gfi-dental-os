'use client';

import React, { useEffect, useState } from 'react';
import Image from 'next/image';
import { useRouter } from 'next/navigation';
import ProfessionalOdontogram from './components/ProfessionalOdontogram';
import { Activity, Brain, Calendar, ShieldCheck, Users, Sparkles, Send, Layers, Grid, PhoneCall, ReceiptText, Truck, LogOut, Menu, X, RotateCcw } from 'lucide-react';
import { getCurrentSession, getTelephonyCallLogs, logoutUser, type AuthenticatedSession, type TelephonyCallLog } from '../../lib/api';
import ECAHWorkflowPanel from '../../components/ECAHWorkflowPanel';
import ClaimsClearinghousePanel from '../../components/ClaimsClearinghousePanel';
import FleetSyncDashboard from '../../components/FleetSyncDashboard';
import Odontogram from '../../components/Odontogram';
import AgentControlPanel from '../../components/AgentControlPanel';
import OutboxOpsPanel from '../../components/OutboxOpsPanel';

export default function GFIDentalDashboard() {
  const router = useRouter();
  const [activeTab, setActiveTab] = useState('copilot');
  const [promptInput, setPromptInput] = useState('');
  const [callLogs, setCallLogs] = useState<TelephonyCallLog[]>([]);
  const [callLogsError, setCallLogsError] = useState('');
  const [callLogsUpdatedAt, setCallLogsUpdatedAt] = useState<Date | null>(null);
  const [logoutError, setLogoutError] = useState('');
  const [loggingOut, setLoggingOut] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [session, setSession] = useState<AuthenticatedSession | null>(null);
  const [selectedPatientId, setSelectedPatientId] = useState<string>('');
  const [selectedPlanId, setSelectedPlanId] = useState<string>('');

  useEffect(() => {
    let active = true;
    void getCurrentSession()
      .then((current) => {
        if (active) setSession(current);
      })
      .catch(() => {
        if (active) setSession(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const [chatHistory, setChatHistory] = useState([
    {
      sender: 'ai',
      text: 'Demo interface only. The clinical copilot is not connected and does not provide clinical advice.',
    },
  ]);

  useEffect(() => {
    if (activeTab !== 'calls') return;

    let mounted = true;
    const refreshCallLogs = async () => {
      try {
        const logs = await getTelephonyCallLogs();
        if (!mounted) return;
        setCallLogs(logs);
        setCallLogsError('');
        setCallLogsUpdatedAt(new Date());
      } catch (error) {
        if (!mounted) return;
        setCallLogsError(error instanceof Error ? error.message : 'Unable to load call activity.');
      }
    };

    void refreshCallLogs();
    const intervalId = window.setInterval(refreshCallLogs, 5000);
    return () => {
      mounted = false;
      window.clearInterval(intervalId);
    };
  }, [activeTab]);

  const handleSendMessage = (e: React.FormEvent) => {
    e.preventDefault();
    if (!promptInput.trim()) return;

    const userMessage = promptInput.trim();
    setPromptInput('');
    setChatHistory((prev) => [
      ...prev,
      { sender: 'user', text: userMessage },
      { sender: 'ai', text: 'Demo only: no clinical analysis was performed and no action was taken.' },
    ]);
  };

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError('');
    try {
      await logoutUser();
      router.replace('/login');
    } catch (error) {
      setLogoutError(error instanceof Error ? error.message : 'Unable to end the current session.');
    } finally {
      setLoggingOut(false);
    }
  };

  const navItems = [
    { name: 'AI Copilot & Charting', icon: Brain, id: 'copilot' },
    { name: 'Professional Odontogram', icon: Grid, id: 'charting' },
    { name: 'Patient Diagnostics', icon: Activity, id: 'diagnostics' },
    { name: 'Smart Scheduling', icon: Calendar, id: 'schedule' },
    { name: 'Call Activity', icon: PhoneCall, id: 'calls' },
    { name: 'ECAH Neural Mesh', icon: Sparkles, id: 'ecah' },
    { name: 'Claims Clearinghouse', icon: ReceiptText, id: 'claims' },
    { name: 'Fleet & Offline Sync', icon: Truck, id: 'fleet' },
    { name: 'Live Agent Command Center', icon: ShieldCheck, id: 'agents' },
    { name: 'Outbox & DLQ Ops', icon: RotateCcw, id: 'outbox' },
    { name: '32-Tooth State Odontogram', icon: Grid, id: 'interactive-odontogram' },
    { name: 'Practice Analytics', icon: Users, id: 'analytics' },
    { name: 'Architecture Matrix', icon: Layers, id: 'matrix' },
  ];

  const parsedPatientId = Number.parseInt(selectedPatientId, 10);
  const parsedPlanId = Number.parseInt(selectedPlanId, 10);
  const hasValidPatientId = Number.isInteger(parsedPatientId) && parsedPatientId > 0;
  const hasValidPlanId = Number.isInteger(parsedPlanId) && parsedPlanId > 0;

  return (
    <div className="min-h-screen bg-black text-white flex font-sans selection:bg-white selection:text-black">
      
      {/* Sidebar Navigation */}
      <aside className={`${mobileNavOpen ? 'fixed inset-y-0 left-0 z-40 flex' : 'hidden md:flex'} w-64 border-r border-neutral-800 bg-[#0A0A0A] p-6 flex-col justify-between select-none`}>
        <div>
          <div className="flex items-center justify-between gap-3 mb-10 px-2">
            <div className="flex items-center gap-3">
              <Image
                src="/LOGO.png"
                alt="GFI Dental OS Logo"
                width={40}
                height={40}
                className="h-10 w-10 rounded-xl object-cover border border-neutral-800 shadow-sm"
              />
              <div>
                <h1 className="font-semibold text-sm tracking-widest text-white">GFI DENTAL</h1>
                <span className="text-[10px] text-neutral-400 font-mono tracking-wider uppercase">Neural OS</span>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setMobileNavOpen(false)}
              aria-label="Close navigation menu"
              className="md:hidden text-neutral-400 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <nav className="space-y-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setActiveTab(item.id);
                    setMobileNavOpen(false);
                  }}
                  className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-xs font-medium transition-all ${
                    isActive
                      ? 'bg-neutral-800 text-white border border-neutral-700 shadow-sm'
                      : 'text-neutral-400 hover:text-white hover:bg-neutral-900'
                  }`}
                >
                  <Icon className={`h-4 w-4 ${isActive ? 'text-white' : 'text-neutral-400'}`} />
                  {item.name}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="p-3.5 rounded-lg bg-neutral-900 border border-neutral-800">
          <div className="flex items-center gap-2 text-[11px] text-neutral-300 mb-1 font-mono">
            <ShieldCheck className="h-3.5 w-3.5 text-white" /> TENANT ISOLATED
          </div>
          <p className="text-[10px] text-neutral-500 font-mono">
            {session ? `Clinic #${session.clinic_id} · ${session.role}` : 'Prototype — sign in for live data'}
          </p>
        </div>
      </aside>

      {/* Main Content Area */}
      <main className="flex-1 flex flex-col h-screen overflow-y-auto bg-black">
        
        <header className="h-16 border-b border-neutral-800 bg-black/80 backdrop-blur px-4 md:px-8 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3 md:gap-4">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
              className="md:hidden text-neutral-300 hover:text-white"
            >
              <Menu className="h-5 w-5" />
            </button>
            <h2 className="text-sm font-medium text-white tracking-wide">Clinical Command Center</h2>
            <span className="px-2.5 py-0.5 rounded-full bg-neutral-900 border border-neutral-800 text-neutral-300 text-[10px] font-mono">
              Prototype v1.0
            </span>
          </div>

          <div className="flex items-center gap-4">
            {logoutError && <span role="alert" className="text-xs text-red-400">{logoutError}</span>}
            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              className="inline-flex items-center gap-2 text-xs text-neutral-300 hover:text-white disabled:opacity-50"
            >
              <LogOut className="h-4 w-4" />
              {loggingOut ? 'Signing out...' : 'Sign out'}
            </button>
            <div className="flex items-center gap-2 px-3 py-1 rounded-md bg-neutral-900 border border-neutral-800 text-[11px] font-mono text-neutral-300">
              <span className="h-1.5 w-1.5 rounded-full bg-white animate-pulse"></span>
              Bridge Active
            </div>
            <div className="h-8 w-8 rounded-full bg-neutral-900 border border-neutral-700 flex items-center justify-center font-bold text-xs text-white">
              GF
            </div>
          </div>
        </header>

        <div className="p-8 max-w-7xl mx-auto w-full space-y-6 flex-1 flex flex-col">
          
          {activeTab === 'copilot' && (
            <>
              <div className="rounded-2xl bg-neutral-900 border border-neutral-800 p-6 shadow-sm shrink-0">
                <div className="max-w-2xl">
                  <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-neutral-800 text-neutral-200 text-[11px] font-medium mb-3">
                    <Sparkles className="h-3 w-3 text-white" /> Prototype Demo
                  </div>
                  <h3 className="text-xl font-semibold tracking-tight text-white mb-2">
                    Clinical Workflow Preview
                  </h3>
                  <p className="text-neutral-400 text-xs leading-relaxed">
                    Sample interface only. No clinical advice, radiograph analysis, or treatment planning is provided here.
                  </p>
                </div>
              </div>

              <div className="flex-1 rounded-2xl bg-neutral-900/50 border border-neutral-800 backdrop-blur p-6 flex flex-col justify-between min-h-[450px]">
                <div className="flex items-center justify-between pb-3 border-b border-neutral-800 mb-4">
                  <div className="flex items-center gap-2 text-xs font-medium text-white">
                    <Brain className="h-4 w-4" /> Clinical Copilot Demo (Not Connected)
                  </div>
                  <span className="text-[11px] font-mono text-neutral-500">No live model</span>
                </div>

                <div className="flex-1 overflow-y-auto space-y-3 pr-2 mb-4 max-h-[300px]">
                  {chatHistory.map((msg, index) => (
                    <div key={index} className={`flex ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}>
                      <div className={`max-w-xl rounded-xl p-3.5 text-xs leading-relaxed ${msg.sender === 'user' ? 'bg-white text-black font-medium rounded-br-none' : 'bg-neutral-900 border border-neutral-800 text-neutral-200 rounded-bl-none'}`}>
                        <p className="whitespace-pre-wrap">{msg.text}</p>
                      </div>
                    </div>
                  ))}
                </div>

                <form onSubmit={handleSendMessage} className="flex gap-3 pt-3 border-t border-neutral-800">
                  <input
                    type="text"
                    value={promptInput}
                    onChange={(e) => setPromptInput(e.target.value)}
                    placeholder="Demo only — do not enter patient information"
                    className="flex-1 bg-black border border-neutral-800 rounded-xl px-4 py-2.5 text-xs text-white placeholder-neutral-600 focus:outline-none focus:border-neutral-600"
                  />
                  <button type="submit" disabled={!promptInput.trim()} className="px-5 py-2.5 rounded-xl bg-white text-black font-medium text-xs disabled:opacity-50 flex items-center gap-2 hover:bg-neutral-200 transition-all">
                    Send <Send className="h-3.5 w-3.5" />
                  </button>
                </form>
              </div>
            </>
          )}

          {activeTab === 'charting' && <ProfessionalOdontogram />}

          {activeTab === 'diagnostics' && (
            <div className="rounded-2xl bg-neutral-900 border border-neutral-800 p-8 space-y-6">
              <h3 className="text-xl font-semibold text-white">Multimodal X-Ray & Radiograph Diagnostics</h3>
              <p className="text-amber-200 text-xs">
                Radiograph processing is not connected in this prototype. No image is uploaded or analyzed.
              </p>
              
              <div className="flex flex-col items-center justify-center border-2 border-dashed border-neutral-800 rounded-2xl p-10 bg-black/40 text-center">
                <Sparkles className="h-5 w-5 text-neutral-500 mb-3" />
                <p className="text-xs text-neutral-300">Radiograph analysis service unavailable</p>
                <p className="text-[11px] text-neutral-500 mt-1">Do not upload clinical images to this demo screen.</p>
              </div>
            </div>
          )}

          {activeTab === 'schedule' && (
            <div className="rounded-2xl bg-neutral-900 border border-neutral-800 p-8 space-y-6">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <h3 className="text-xl font-semibold text-white">Smart AI Scheduling & Triage</h3>
                <span className="px-2.5 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/30 text-amber-200 text-[10px] font-mono">
                  Synthetic demo preview
                </span>
              </div>
              <p className="text-neutral-400 text-xs">Static layout preview only. Connect live appointments via /api/v1/appointments.</p>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {['Emergency Slot (09:00 AM)', 'Root Canal Priority (11:30 AM)', 'Routine Cleaning (03:00 PM)'].map((slot, i) => (
                  <div key={i} className="p-5 rounded-xl bg-black border border-neutral-800">
                    <span className="text-[10px] font-mono text-neutral-400">Sample slot</span>
                    <h4 className="font-medium text-white text-sm mt-1">{slot}</h4>
                    <span className="mt-3 inline-block px-2 py-0.5 rounded bg-neutral-900 border border-neutral-800 text-neutral-300 text-[10px] font-mono">Demo only</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {activeTab === 'analytics' && (
            <div className="rounded-2xl bg-neutral-900 border border-neutral-800 p-8 space-y-6">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <h3 className="text-xl font-semibold text-white">Enterprise Practice Analytics</h3>
                <span className="px-2.5 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/30 text-amber-200 text-[10px] font-mono">
                  Synthetic demo metrics
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                <div className="p-6 rounded-xl bg-black border border-neutral-800">
                  <p className="text-neutral-400 text-[11px] font-mono">Scans Analyzed (Demo)</p>
                  <h4 className="text-2xl font-semibold text-white mt-2">1,428</h4>
                </div>
                <div className="p-6 rounded-xl bg-black border border-neutral-800">
                  <p className="text-neutral-400 text-[11px] font-mono">Example Accuracy (Synthetic)</p>
                  <h4 className="text-2xl font-semibold text-white mt-2">99.4%</h4>
                </div>
                <div className="p-6 rounded-xl bg-black border border-neutral-800">
                  <p className="text-neutral-400 text-[11px] font-mono">Clinic Scope</p>
                  <h4 className="text-2xl font-semibold text-white mt-2">{session ? `Clinic #${session.clinic_id}` : 'Unauthenticated'}</h4>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'ecah' && <ECAHWorkflowPanel />}
          {activeTab === 'claims' && <ClaimsClearinghousePanel />}
          {activeTab === 'fleet' && <FleetSyncDashboard />}
          {activeTab === 'outbox' && <OutboxOpsPanel />}
          {activeTab === 'agents' && (
            <div className="space-y-6">
              <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
                <div>
                  <h2 className="text-2xl font-bold text-white">Autonomous Execution Engine</h2>
                  <p className="text-sm text-neutral-400">Draft-only operational agents scoped to your authenticated clinic session.</p>
                </div>
                <label className="text-xs text-neutral-400">
                  Treatment Plan ID
                  <input
                    type="number"
                    min={1}
                    value={selectedPlanId}
                    onChange={(e) => setSelectedPlanId(e.target.value)}
                    placeholder="Enter ID"
                    className="ml-2 w-28 rounded-lg border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-xs text-white"
                  />
                </label>
              </div>
              {session ? (
                hasValidPlanId ? (
                  <AgentControlPanel clinicId={session.clinic_id} defaultTreatmentPlanId={parsedPlanId} />
                ) : (
                  <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-6 text-xs text-neutral-400">
                    Enter a valid clinic-scoped Treatment Plan ID above to run draft agents for Clinic #{session.clinic_id}.
                  </div>
                )
              ) : (
                <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-6 text-xs text-amber-200">
                  Sign in with a verified clinic session to access the agent command center.
                </div>
              )}
            </div>
          )}
          {activeTab === 'interactive-odontogram' && (
            <div className="space-y-6">
              <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
                <div>
                  <h2 className="text-2xl font-bold text-white">Live Odontogram State</h2>
                  <p className="text-sm text-neutral-400">Click to record treatment plans scoped to your clinic and selected patient.</p>
                </div>
                <label className="text-xs text-neutral-400">
                  Patient ID
                  <input
                    type="number"
                    min={1}
                    value={selectedPatientId}
                    onChange={(e) => setSelectedPatientId(e.target.value)}
                    placeholder="Enter ID"
                    className="ml-2 w-28 rounded-lg border border-neutral-700 bg-neutral-900 px-2.5 py-1.5 text-xs text-white"
                  />
                </label>
              </div>
              {session ? (
                hasValidPatientId ? (
                  <Odontogram key={`${session.clinic_id}:${parsedPatientId}`} clinicId={session.clinic_id} patientId={parsedPatientId} />
                ) : (
                  <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-6 text-xs text-neutral-400">
                    Enter a valid clinic-scoped Patient ID above to load the odontogram for Clinic #{session.clinic_id}.
                  </div>
                )
              ) : (
                <div className="rounded-xl border border-neutral-800 bg-neutral-950 p-6 text-xs text-amber-200">
                  Sign in with a verified clinic session to edit the live odontogram.
                </div>
              )}
            </div>
          )}

          {activeTab === 'calls' && (
            <section className="space-y-5">
              <div className="flex items-end justify-between gap-4 border-b border-neutral-800 pb-4">
                <div>
                  <h3 className="text-lg font-semibold text-white">Clinic Call Activity</h3>
                  <p className="mt-1 text-xs text-neutral-400">Recent telephony events for your clinic.</p>
                </div>
                <span className="text-[11px] font-mono text-neutral-500">
                  {callLogsError
                    ? callLogsError.toLowerCase().includes('sign in') || callLogsError.toLowerCase().includes('session')
                      ? 'Sign-in required'
                      : 'Feed unavailable'
                    : callLogsUpdatedAt
                      ? `Updated ${callLogsUpdatedAt.toLocaleTimeString()}`
                      : 'Connecting'}
                </span>
              </div>
              {callLogsError ? (
                <div className="border border-neutral-800 bg-neutral-950 p-5 text-sm text-neutral-300">
                  <p>{callLogsError}</p>
                  {callLogsError.toLowerCase().includes('sign in') || callLogsError.toLowerCase().includes('session') ? (
                    <a href="/login" className="mt-3 inline-block text-white underline underline-offset-4">Go to sign in</a>
                  ) : null}
                </div>
              ) : callLogs.length === 0 ? (
                <div className="border border-neutral-800 bg-neutral-950 p-5 text-sm text-neutral-400">
                  No call events recorded for this clinic yet.
                </div>
              ) : (
                <div className="overflow-x-auto border border-neutral-800">
                  <table className="w-full min-w-[620px] text-left text-sm">
                    <thead className="bg-neutral-950 text-[11px] uppercase text-neutral-500">
                      <tr>
                        <th className="px-4 py-3 font-medium">Received</th>
                        <th className="px-4 py-3 font-medium">Status</th>
                        <th className="px-4 py-3 font-medium">Intent</th>
                        <th className="px-4 py-3 text-right font-medium">Processing</th>
                      </tr>
                    </thead>
                    <tbody>
                      {callLogs.map((call) => (
                        <tr key={call.id} className="border-t border-neutral-800 text-neutral-300">
                          <td className="px-4 py-3">{new Date(call.created_at).toLocaleString()}</td>
                          <td className="px-4 py-3 capitalize">{call.status}</td>
                          <td className="px-4 py-3">{call.intent ?? 'Pending'}</td>
                          <td className="px-4 py-3 text-right font-mono text-xs">
                            {call.processing_ms === null ? '—' : `${call.processing_ms} ms`}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {activeTab === 'matrix' && (
            <div className="rounded-2xl bg-neutral-900 border border-neutral-800 p-8 space-y-6">
              <div>
                <h3 className="text-xl font-semibold text-white">Enterprise Architecture & Impact Matrix</h3>
                <p className="text-neutral-400 text-xs mt-1">Direct mapping of clinic operational bottlenecks to GFI Neural Core solutions.</p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[
                  { bottleneck: 'Time Waste', solution: 'Autonomous Workflow Engines' },
                  { bottleneck: 'Missed Follow-Ups', solution: 'Automated Patient Re-engagement' },
                  { bottleneck: 'No-Shows', solution: 'Smart Confirmation & Reminders' },
                  { bottleneck: 'Stalled Treatments', solution: 'Cross-Departmental Coordination' },
                  { bottleneck: 'Revenue Leakage', solution: 'Automated Billing & ADA Coding' },
                  { bottleneck: 'Manual Admin Tasks', solution: 'Generative AI Administrative Agent' },
                  { bottleneck: 'Information Silos', solution: 'Unified Dental Knowledge Graph' },
                  { bottleneck: 'Management Blind Spots', solution: 'Real-Time Clinical Command Center' },
                ].map((item, idx) => (
                  <div key={idx} className="p-4 rounded-xl bg-black border border-neutral-800 flex items-center justify-between">
                    <div>
                      <span className="text-[10px] font-mono text-neutral-500 uppercase">Bottleneck</span>
                      <h4 className="text-xs font-semibold text-neutral-300 mt-0.5">{item.bottleneck}</h4>
                    </div>
                    <div className="text-right">
                      <span className="text-[10px] font-mono text-white uppercase">GFI Solution</span>
                      <h4 className="text-xs font-medium text-white mt-0.5">{item.solution}</h4>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

        </div>
      </main>
    </div>
  );
}