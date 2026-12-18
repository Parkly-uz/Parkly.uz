'use client';

import React, { useState, useEffect } from 'react';
import AppShell from '@/components/layout/AppShell';
import { Users, Search, Filter, ShieldAlert, Clock, CheckCircle2, ArrowRight, Download } from 'lucide-react';

interface SessionItem {
  id: string;
  plate: string;
  slot: string;
  floor: number;
  entryTime: Date;
  exitTime: Date | null;
  amountPaid: number;
  currentFee: number;
  isGracePeriod: boolean;
  status: 'active' | 'completed' | 'grace';
}

export default function SessionsPage() {
  const [searchQuery, setSearchQuery] = useState('');
  const [filterStatus, setFilterStatus] = useState<'all' | 'active' | 'grace' | 'completed'>('all');
  const [successMsg, setSuccessMsg] = useState('');
  const [isMounted, setIsMounted] = useState(false);

  const [sessions, setSessions] = useState<SessionItem[]>([]);

  const fetchSessions = async () => {
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
      const res = await fetch(`${apiBase}/api/v1/sessions/history?limit=100`, { cache: 'no-store' });
      if (!res.ok) return;
      const data = await res.json();
      const mapped: SessionItem[] = (data.sessions || []).map((s: {
        session_id: string;
        plate_number: string;
        slot_number: string | null;
        entry_time: string;
        exit_time: string | null;
        amount_paid: number;
        current_fee?: number;
        is_grace_period?: boolean;
        status: string;
      }) => {
        const entry = new Date(s.entry_time);
        const exit = s.exit_time ? new Date(s.exit_time) : null;
        const isGrace = Boolean(s.is_grace_period);
        const st: 'active' | 'completed' | 'grace' =
          s.status === 'COMPLETED' ? 'completed' : isGrace ? 'grace' : 'active';
        return {
          id: s.session_id,
          plate: s.plate_number,
          slot: s.slot_number || '-',
          floor: 1,
          entryTime: entry,
          exitTime: exit,
          amountPaid: Number(s.amount_paid) || 0,
          currentFee: Number(s.current_fee ?? s.amount_paid) || 0,
          isGracePeriod: isGrace,
          status: st,
        };
      });
      setSessions(mapped);
    } catch (error) {
      console.error('Error fetching sessions:', error);
    }
  };

  useEffect(() => {
    setIsMounted(true);
    fetchSessions();
    const poll = setInterval(fetchSessions, 3000);
    return () => clearInterval(poll);
  }, []);

  // Live timer tick every second
  const [, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setTick((t) => t + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  const formatDuration = (entry: Date, exit: Date | null) => {
    const endMs = exit ? exit.getTime() : Date.now();
    const diffMs = Math.max(0, endMs - entry.getTime());
    const diffSec = Math.floor(diffMs / 1000);
    const hrs = Math.floor(diffSec / 3600);
    const mins = Math.floor((diffSec % 3600) / 60);
    const secs = diffSec % 60;
    return `${hrs.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  };

  const calculateFee = (entry: Date) => {
    const diffMins = Math.floor((Date.now() - entry.getTime()) / (1000 * 60));
    if (diffMins <= 15) return 0; // Grace period free
    const hours = Math.ceil(diffMins / 60);
    return hours * 5000; // 5000 sum per hour
  };

  const handleExitSession = async (sessionId: string, plate: string) => {
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
      const res = await fetch(`${apiBase}/api/v1/gate/exit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plate_number: plate, payment_status: 'SUCCESS' }),
      });
      if (res.ok) {
        await fetchSessions();
        setSuccessMsg(`Seans yakunlandi va shlagbaum ochildi (${plate})`);
        setTimeout(() => setSuccessMsg(''), 4000);
      }
    } catch (error) {
      console.error('Error exiting session:', error);
    }
  };

  const filteredSessions = sessions.filter((s) => {
    const matchesSearch = s.plate.toLowerCase().includes(searchQuery.toLowerCase()) || s.slot.toLowerCase().includes(searchQuery.toLowerCase());
    if (filterStatus === 'active') return matchesSearch && s.status !== 'completed';
    if (filterStatus === 'grace') return matchesSearch && s.status === 'grace';
    if (filterStatus === 'completed') return matchesSearch && s.status === 'completed';
    return matchesSearch;
  });

  if (!isMounted) return null;

  return (
    <AppShell>
      <div className="space-y-8">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="px-3 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-bold uppercase tracking-wider">
                Live Parking Sessions
              </span>
              <h2 className="text-2xl font-bold text-white tracking-tight">Jonli To&apos;xtash Seanslari</h2>
            </div>
            <p className="text-sm text-slate-400 mt-1">Real vaqt rejimidagi taymerlar, grace period va shlagbaum boshqaruvi</p>
          </div>
        </div>

        {successMsg && (
          <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs font-bold flex items-center gap-2">
            <CheckCircle2 className="w-5 h-5" /> {successMsg}
          </div>
        )}

        {/* Filters & Search */}
        <div className="bg-slate-900 p-6 rounded-3xl border border-slate-800 shadow-xl flex flex-col md:flex-row items-center justify-between gap-4">
          <div className="relative w-full md:w-96">
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Avto raqam yoki slot bo'yicha qidirish..."
              className="w-full pl-11 pr-4 py-3 bg-slate-950 border border-slate-800 rounded-2xl text-sm text-white placeholder:text-slate-600 focus:outline-none focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
            <button
              onClick={() => setFilterStatus('all')}
              className={`px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
                filterStatus === 'all' ? 'bg-emerald-500 text-slate-950 shadow-md' : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
              }`}
            >
              Barchasi ({sessions.length})
            </button>
            <button
              onClick={() => setFilterStatus('active')}
              className={`px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
                filterStatus === 'active' ? 'bg-emerald-500 text-slate-950 shadow-md' : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
              }`}
            >
              Ichkarida ({sessions.filter((s) => s.status !== 'completed').length})
            </button>
            <button
              onClick={() => setFilterStatus('grace')}
              className={`px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
                filterStatus === 'grace' ? 'bg-emerald-500 text-slate-950 shadow-md' : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
              }`}
            >
              Grace Period
            </button>
            <button
              onClick={() => setFilterStatus('completed')}
              className={`px-4 py-2.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
                filterStatus === 'completed' ? 'bg-emerald-500 text-slate-950 shadow-md' : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
              }`}
            >
              Chiqib ketganlar / Tarix ({sessions.filter((s) => s.status === 'completed').length})
            </button>
          </div>
        </div>

        {/* Sessions Table */}
        <div className="bg-slate-900 rounded-3xl border border-slate-800 shadow-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-xs font-semibold text-slate-400 uppercase tracking-wider bg-slate-950/40">
                  <th className="py-4 px-6">ID</th>
                  <th className="py-4 px-6">Avto Raqam</th>
                  <th className="py-4 px-6">Slot</th>
                  <th className="py-4 px-6">Kirish Vaqti</th>
                  <th className="py-4 px-6">Davomiyligi (Timer)</th>
                  <th className="py-4 px-6">Hisoblangan Summa</th>
                  <th className="py-4 px-6">Status</th>
                  <th className="py-4 px-6 text-right">Amallar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 text-sm">
                {filteredSessions.map((s) => {
                  const isCompleted = s.status === 'completed';
                  const isGrace = s.status === 'grace';
                  const fee = isCompleted ? s.amountPaid : s.currentFee;

                  return (
                    <tr key={s.id} className="hover:bg-slate-800/40 transition-colors">
                      <td className="py-4 px-6 font-mono text-xs text-slate-400">{s.id}</td>
                      <td className="py-4 px-6 font-mono font-bold">
                        <span className="inline-block px-3 py-1 rounded-lg bg-amber-100 text-slate-950 border border-amber-300 shadow-xs tracking-wider text-xs">
                          {s.plate}
                        </span>
                      </td>
                      <td className="py-4 px-6 font-semibold text-slate-200">{s.slot} <span className="text-xs text-slate-500 font-normal">({s.floor}-qavat)</span></td>
                      <td className="py-4 px-6 text-slate-400 text-xs">
                        <div>{s.entryTime.toLocaleTimeString()}</div>
                        {s.exitTime && <div className="text-slate-500">Chiqdi: {s.exitTime.toLocaleTimeString()}</div>}
                      </td>
                      <td className="py-4 px-6 font-mono text-emerald-400 font-bold text-xs flex items-center gap-1.5 pt-5">
                        <Clock className="w-3.5 h-3.5 text-emerald-500" /> {formatDuration(s.entryTime, s.exitTime)}
                      </td>
                      <td className="py-4 px-6 font-bold text-white">
                        {fee === 0 ? <span className="text-emerald-400 font-semibold">0 so&apos;m</span> : `${fee.toLocaleString()} so'm`}
                      </td>
                      <td className="py-4 px-6">
                        {isCompleted ? (
                          <span className="px-2.5 py-1 rounded-lg bg-slate-800 text-slate-300 border border-slate-700 text-xs font-semibold">
                            Chiqib ketgan
                          </span>
                        ) : isGrace ? (
                          <span className="px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-semibold">
                            Grace Period (Bepul)
                          </span>
                        ) : (
                          <span className="px-2.5 py-1 rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/20 text-xs font-semibold">
                            Faol Seans
                          </span>
                        )}
                      </td>
                      <td className="py-4 px-6 text-right">
                        {isCompleted ? (
                          <span className="text-xs text-slate-500 font-medium">Yakunlangan</span>
                        ) : (
                          <button
                            onClick={() => handleExitSession(s.id, s.plate)}
                            className="px-4 py-2 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 border border-rose-500/30 text-xs font-bold transition-all cursor-pointer"
                          >
                            Shlagbaumni Ochish
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
