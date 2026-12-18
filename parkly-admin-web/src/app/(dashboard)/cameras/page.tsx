'use client';

import React, { useState, useEffect } from 'react';
import AppShell from '@/components/layout/AppShell';
import { Camera, CheckCircle2, Edit3, Unlock, Wifi, WifiOff, RefreshCw } from 'lucide-react';

interface SessionLog {
  session_id: string;
  plate_number: string;
  slot_number: string | null;
  entry_time: string;
  exit_time: string | null;
  status: string;
}

interface CamLiveInfo {
  connected: boolean;
  status: string;
  plate: string;
  gate_open: boolean;
}

export default function CamerasPage() {
  const [manualPlate, setManualPlate] = useState('');
  const [selectedGate, setSelectedGate] = useState<'entry' | 'exit'>('entry');
  const [successMsg, setSuccessMsg] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [streamKey, setStreamKey] = useState(1);
  const [logs, setLogs] = useState<SessionLog[]>([]);
  const [liveStatus, setLiveStatus] = useState<{ entry: CamLiveInfo; exit: CamLiveInfo }>({
    entry: { connected: false, status: 'offline', plate: '', gate_open: false },
    exit: { connected: false, status: 'offline', plate: '', gate_open: false },
  });

  const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

  const fetchLogsAndStatus = async () => {
    try {
      const [logRes, stRes] = await Promise.all([
        fetch(`${apiBase}/api/v1/sessions/history?limit=15`, { cache: 'no-store' }),
        fetch(`${apiBase}/api/v1/cameras/live-status`, { cache: 'no-store' }),
      ]);
      if (logRes.ok) {
        const d = await logRes.json();
        setLogs(d.sessions || []);
      }
      if (stRes.ok) {
        const st = await stRes.json();
        if (st.entry && st.exit) setLiveStatus(st);
      }
    } catch {
      // ignore offline
    }
  };

  useEffect(() => {
    fetchLogsAndStatus();
    const logTimer = setInterval(fetchLogsAndStatus, 2500);
    return () => {
      clearInterval(logTimer);
    };
  }, []);

  const handleManualOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualPlate.trim()) return;
    setIsSubmitting(true);
    try {
      const res = await fetch(`${apiBase}/api/v1/gate/manual-open`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ gate: selectedGate, plate_number: manualPlate.trim() }),
      });
      if (res.ok) {
        const data = await res.json();
        const dbMsg = data.db_result?.message || '';
        setSuccessMsg(`Shlagbaum (${selectedGate.toUpperCase()}) ochildi: ${manualPlate.toUpperCase()}${dbMsg ? ` — ${dbMsg}` : ''}`);
        setManualPlate('');
        await fetchLogsAndStatus();
        setTimeout(() => setSuccessMsg(''), 5000);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-8">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="px-3 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-bold uppercase tracking-wider">
                ESP32-CAM Live & ANPR
              </span>
              <h2 className="text-2xl font-bold text-white tracking-tight">ANPR Kameralar Nazorati</h2>
            </div>
            <p className="text-sm text-slate-400 mt-1">
              <code>cam_test_window.py</code> va ESP32-CAM lardan (192.168.4.20 / 192.168.4.21) jonli video hamda qo&apos;lda boshqarish
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`px-3.5 py-2 rounded-xl text-xs font-bold border flex items-center gap-2 ${
                liveStatus.entry.connected || liveStatus.exit.connected
                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                  : 'bg-slate-900 text-slate-400 border-slate-800'
              }`}
            >
              {liveStatus.entry.connected || liveStatus.exit.connected ? (
                <><Wifi className="w-4 h-4" /> cam_test_window.py Ulangan</>
              ) : (
                <><WifiOff className="w-4 h-4" /> To&apos;g&apos;ridan-to&apos;g&apos;ri Rejim</>
              )}
            </span>
            <button
              onClick={() => setStreamKey((k) => k + 1)}
              className="px-3.5 py-2 rounded-xl text-xs font-bold bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-800 flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" /> Qayta ulanish
            </button>
          </div>
        </div>

        {successMsg && (
          <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs font-bold flex items-center gap-2 shadow-lg">
            <CheckCircle2 className="w-5 h-5" /> {successMsg}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Entry & Exit Live Feeds */}
          <div className="lg:col-span-2 grid grid-cols-1 md:grid-cols-2 gap-6">
            {[
              { id: 'entry' as const, title: 'Kirish Kamerasi (CAM-01)', ip: '192.168.4.20' },
              { id: 'exit' as const, title: 'Chiqish Kamerasi (CAM-02)', ip: '192.168.4.21' },
            ].map((cam) => {
              const info = liveStatus[cam.id];
              return (
                <div key={cam.id} className="bg-slate-900 rounded-3xl border border-slate-800 shadow-2xl p-5">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2.5">
                      <span className={`w-2.5 h-2.5 rounded-full ${info.connected ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'}`}></span>
                      <h3 className="text-sm font-bold text-white">{cam.title}</h3>
                    </div>
                    <span className="px-2.5 py-1 rounded-lg bg-slate-800 text-emerald-400 text-[11px] font-mono font-bold">
                      {cam.ip}
                    </span>
                  </div>
                  <div className="relative w-full h-64 bg-slate-950 rounded-2xl border border-slate-800 flex items-center justify-center overflow-hidden">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      key={`${cam.id}-${streamKey}`}
                      src={`${apiBase}/api/v1/cameras/${cam.id}/mjpeg?k=${streamKey}`}
                      alt={cam.title}
                      className="w-full h-full object-cover"
                      onError={() => {
                        setTimeout(() => setStreamKey((k) => k + 1), 2000);
                      }}
                    />
                    <div className="pointer-events-none absolute top-2 right-2 px-2.5 py-1 rounded-lg bg-slate-950/85 border border-slate-800 text-[11px] font-bold flex items-center gap-1.5">
                      <span className={info.gate_open ? 'text-emerald-400' : info.plate ? 'text-amber-400' : 'text-slate-400'}>
                        {info.gate_open ? `OCHIQ: ${info.plate}` : info.plate ? info.plate : 'SHLAGBAUM: YOPIQ'}
                      </span>
                    </div>
                    <div className="pointer-events-none absolute bottom-2 left-2 px-2.5 py-1 rounded-lg bg-slate-950/80 border border-slate-800 text-[11px] font-mono text-slate-300 flex items-center gap-1.5">
                      <Camera className="w-3.5 h-3.5 text-emerald-400" /> {info.connected ? info.status.toUpperCase() : 'LIVE SNAPSHOT'}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Manual Plate Override Panel */}
          <div className="bg-slate-900 rounded-3xl border border-slate-800 shadow-xl p-6 flex flex-col justify-between">
            <div>
              <div className="flex items-center gap-3 border-b border-slate-800 pb-4 mb-6">
                <div className="w-10 h-10 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
                  <Edit3 className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="font-bold text-white text-base">Qo&apos;lda Kiritish</h3>
                  <p className="text-xs text-slate-400">Bazaga yozib shlagbaumni ochish</p>
                </div>
              </div>

              <form onSubmit={handleManualOverride} className="space-y-4">
                <div className="space-y-2">
                  <label className="text-xs font-semibold text-slate-300 uppercase tracking-wider">Shlagbaum</label>
                  <select
                    value={selectedGate}
                    onChange={(e) => setSelectedGate(e.target.value as 'entry' | 'exit')}
                    className="w-full px-4 py-3 bg-slate-950 border border-slate-800 rounded-2xl text-sm text-white focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                  >
                    <option value="entry">GATE-01 (Kirish — 192.168.4.20)</option>
                    <option value="exit">GATE-02 (Chiqish — 192.168.4.21)</option>
                  </select>
                </div>

                <div className="space-y-2">
                  <label className="text-xs font-semibold text-slate-300 uppercase tracking-wider">Avto Raqami</label>
                  <input
                    type="text"
                    required
                    value={manualPlate}
                    onChange={(e) => setManualPlate(e.target.value)}
                    placeholder="Masalan: 01A777AA"
                    className="w-full px-4 py-3 bg-slate-950 border border-slate-800 rounded-2xl text-sm text-amber-300 font-mono font-bold tracking-wider placeholder:text-slate-600 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                  />
                </div>

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full py-3.5 bg-gradient-to-r from-emerald-500 to-cyan-500 hover:from-emerald-400 hover:to-cyan-400 text-slate-950 font-bold rounded-2xl transition-all shadow-lg shadow-emerald-500/20 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50 text-xs"
                >
                  <Unlock className="w-4 h-4" /> Tasdiqlash va Shlagbaumni Ochish
                </button>
              </form>
            </div>

            <div className="p-4 rounded-2xl bg-slate-950 border border-slate-800 text-[11px] text-slate-400 mt-6 space-y-1">
              <p className="font-bold text-slate-300">Eslatma:</p>
              <p>Yuborilgan raqam SQLite bazaga yoziladi, OLED ekranga chiqadi va shlagbaum ochiladi.</p>
            </div>
          </div>
        </div>

        {/* Live OCR Recognition Log Table */}
        <div className="bg-slate-900 rounded-3xl border border-slate-800 shadow-xl p-6">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h3 className="font-bold text-white text-base">Bazadagi ANPR Kirish-Chiqish Jurnali</h3>
              <p className="text-xs text-slate-400">SQLite bazadan olingan so&apos;nggi seanslar</p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-xs font-semibold text-slate-400 uppercase tracking-wider bg-slate-950/40">
                  <th className="py-4 px-6">Seans ID</th>
                  <th className="py-4 px-6">O&apos;qilgan Raqam</th>
                  <th className="py-4 px-6">Slot</th>
                  <th className="py-4 px-6">Holati</th>
                  <th className="py-4 px-6">Kirish Vaqti</th>
                  <th className="py-4 px-6">Chiqish Vaqti</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 text-sm">
                {logs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-slate-500 text-xs">
                      Hozircha seanslar mavjud emas.
                    </td>
                  </tr>
                ) : (
                  logs.map((log) => (
                    <tr key={log.session_id} className="hover:bg-slate-800/40 transition-colors">
                      <td className="py-4 px-6 font-mono text-xs text-slate-400">{log.session_id}</td>
                      <td className="py-4 px-6 font-mono font-bold">
                        <span className="inline-block px-3 py-1 rounded bg-amber-100 text-slate-950 border border-amber-300 text-xs">
                          {log.plate_number}
                        </span>
                      </td>
                      <td className="py-4 px-6 text-slate-200 font-semibold">{log.slot_number || '-'}</td>
                      <td className="py-4 px-6">
                        <span
                          className={`px-2.5 py-1 rounded-lg text-xs font-semibold ${
                            log.status === 'ACTIVE'
                              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                              : 'bg-slate-800 text-slate-300 border border-slate-700'
                          }`}
                        >
                          {log.status === 'ACTIVE' ? 'Ichkarida' : 'Chiqib ketgan'}
                        </span>
                      </td>
                      <td className="py-4 px-6 text-slate-400 text-xs">{new Date(log.entry_time).toLocaleTimeString()}</td>
                      <td className="py-4 px-6 text-slate-400 text-xs">
                        {log.exit_time ? new Date(log.exit_time).toLocaleTimeString() : '-'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
