'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import AppShell from '@/components/layout/AppShell';
import { Clock, ArrowUpRight, TrendingUp } from 'lucide-react';

interface SlotStatusResponse {
  total_slots: number;
  free_slots: number;
  occupied_slots: number;
  reserved_slots: number;
}

interface SessionRecord {
  session_id: string;
  plate_number: string;
  slot_number: string | null;
  entry_time: string;
  exit_time: string | null;
  amount_paid: number;
  status: 'ACTIVE' | 'COMPLETED';
}

export default function DashboardPage() {
  const [slotStats, setSlotStats] = useState<SlotStatusResponse>({
    total_slots: 8,
    free_slots: 8,
    occupied_slots: 0,
    reserved_slots: 0,
  });
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [backendOnline, setBackendOnline] = useState(false);

  const loadData = async () => {
    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
    try {
      const [slotsRes, histRes] = await Promise.all([
        fetch(`${apiBase}/api/v1/slots/status`, { cache: 'no-store' }),
        fetch(`${apiBase}/api/v1/sessions/history?limit=15`, { cache: 'no-store' }),
      ]);
      if (slotsRes.ok) {
        const sData = await slotsRes.json();
        setSlotStats(sData);
        setBackendOnline(true);
      }
      if (histRes.ok) {
        const hData = await histRes.json();
        setSessions(hData.sessions || []);
      }
    } catch {
      setBackendOnline(false);
    }
  };

  useEffect(() => {
    loadData();
    const timer = setInterval(loadData, 3000);
    return () => clearInterval(timer);
  }, []);

  const totalRevenue = sessions.reduce((acc, s) => acc + (Number(s.amount_paid) || 0), 0);

  return (
    <AppShell>
      <div className="space-y-8">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h2 className="text-2xl font-bold text-white tracking-tight">Dashboard & Monitoring</h2>
            <p className="text-sm text-slate-400 mt-1">Real vaqt rejimidagi ko&apos;rsatkichlar va jonli faoliyat jurnali</p>
          </div>
          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-xl text-xs font-semibold border ${
                backendOnline
                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                  : 'bg-rose-500/10 text-rose-400 border-rose-500/20'
              }`}
            >
              <span className={`w-2 h-2 rounded-full ${backendOnline ? 'bg-emerald-500 animate-ping' : 'bg-rose-500'}`}></span>
              {backendOnline ? 'FastAPI SQLite Live' : 'Backend Offline'}
            </span>
          </div>
        </div>

        {/* 4 ta asosiy statistika kartasi */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          <div className="relative overflow-hidden p-6 rounded-3xl bg-gradient-to-br from-[#0F172A] via-slate-900 to-[#0066FF]/30 border border-slate-800 shadow-xl flex flex-col justify-between">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Jami tushum (Baza)</span>
              <div className="w-10 h-10 rounded-2xl bg-blue-500/20 text-blue-400 flex items-center justify-center">
                <TrendingUp className="w-5 h-5" />
              </div>
            </div>
            <div className="mt-4">
              <h3 className="text-3xl font-extrabold text-white tracking-tight">
                {totalRevenue.toLocaleString()} <span className="text-xs font-normal text-slate-400">so&apos;m</span>
              </h3>
              <span className="inline-flex items-center gap-1 mt-2 text-xs font-semibold text-emerald-400 bg-emerald-500/10 px-2.5 py-1 rounded-lg border border-emerald-500/20">
                <ArrowUpRight className="w-3.5 h-3.5" /> {sessions.length} ta qayd etilgan seans
              </span>
            </div>
          </div>

          <div className="p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl flex flex-col justify-between">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Bo&apos;sh joylar</span>
              <span className="px-3 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-bold">
                ERKIN
              </span>
            </div>
            <div className="mt-4">
              <h3 className="text-3xl font-extrabold text-white tracking-tight">
                {slotStats.free_slots} <span className="text-sm font-normal text-slate-500">/ {slotStats.total_slots}</span>
              </h3>
              <p className="text-xs text-slate-400 mt-2">A01–A04 va B01–B04 zonalari bo&apos;yicha</p>
            </div>
          </div>

          <div className="p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl flex flex-col justify-between">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Band joylar</span>
              <span className="px-3 py-1 rounded-full bg-rose-500/10 text-rose-400 border border-rose-500/20 text-xs font-bold">
                BAND
              </span>
            </div>
            <div className="mt-4">
              <h3 className="text-3xl font-extrabold text-white tracking-tight">
                {slotStats.occupied_slots} <span className="text-sm font-normal text-slate-500">/ {slotStats.total_slots}</span>
              </h3>
              <p className="text-xs text-slate-400 mt-2">Hozirda avtoturargohda turganlar</p>
            </div>
          </div>

          <div className="p-6 rounded-3xl bg-slate-900 border border-slate-800 shadow-xl flex flex-col justify-between">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Oldindan bronlar</span>
              <span className="px-3 py-1 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/20 text-xs font-bold">
                REZERV
              </span>
            </div>
            <div className="mt-4">
              <h3 className="text-3xl font-extrabold text-white tracking-tight">
                {slotStats.reserved_slots} <span className="text-sm font-normal text-slate-500">ta</span>
              </h3>
              <p className="text-xs text-slate-400 mt-2">Rezerv qilingan slotlar</p>
            </div>
          </div>
        </div>

        {/* Jonli faollik jurnali */}
        <div className="bg-slate-900 rounded-3xl border border-slate-800 shadow-xl p-6">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h3 className="text-lg font-bold text-white">Jonli faollik jurnali (Recent Activity)</h3>
              <p className="text-xs text-slate-400">ANPR kameralari orqali bazaga yozilgan oxirgi avtomashinalar</p>
            </div>
            <Link
              href="/sessions"
              className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold rounded-xl transition-colors"
            >
              Barchasini ko&apos;rish
            </Link>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-xs font-semibold text-slate-400 uppercase tracking-wider">
                  <th className="py-3.5 px-4">Avtomobil Raqami</th>
                  <th className="py-3.5 px-4">Slot</th>
                  <th className="py-3.5 px-4">Qavat</th>
                  <th className="py-3.5 px-4">Holati</th>
                  <th className="py-3.5 px-4">Vaqti</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 text-sm">
                {sessions.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-slate-500 text-xs">
                      Hozircha bazada kirish/chiqish qaydlari yo&apos;q.
                    </td>
                  </tr>
                ) : (
                  sessions.map((act) => {
                    const isEntry = act.status === 'ACTIVE';
                    const timeStr = new Date(isEntry ? act.entry_time : act.exit_time || act.entry_time).toLocaleTimeString([], {
                      hour: '2-digit',
                      minute: '2-digit',
                      second: '2-digit',
                    });
                    return (
                      <tr key={act.session_id} className="hover:bg-slate-800/40 transition-colors">
                        <td className="py-4 px-4 font-mono font-bold">
                          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-amber-100 text-slate-950 border border-amber-300 shadow-xs tracking-wider text-xs">
                            {act.plate_number}
                          </span>
                        </td>
                        <td className="py-4 px-4 font-semibold text-slate-200">{act.slot_number || '-'}</td>
                        <td className="py-4 px-4 text-slate-400">1-Qavat</td>
                        <td className="py-4 px-4">
                          <span
                            className={`inline-flex px-2.5 py-1 rounded-lg text-xs font-semibold ${
                              isEntry
                                ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                                : 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                            }`}
                          >
                            {isEntry ? 'Ichkarida (Kirish)' : 'Chiqib ketgan'}
                          </span>
                        </td>
                        <td className="py-4 px-4 text-slate-400 text-xs flex items-center gap-1.5">
                          <Clock className="w-3.5 h-3.5 text-slate-500" /> {timeStr}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
