'use client';

import React, { useState, useEffect } from 'react';
import AppShell from '@/components/layout/AppShell';
import { CheckCircle2, Unlock, Lock, RefreshCw, Wifi, WifiOff } from 'lucide-react';

interface DeviceInfo {
  id: string;
  name: string;
  online: boolean;
  info: { rssi?: number; up?: number; gate?: number } | null;
}

export default function AlertsPage() {
  const [isLoading, setIsLoading] = useState(false);
  const [successMsg, setSuccessMsg] = useState('');
  const [devices, setDevices] = useState<DeviceInfo[]>([]);

  const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

  const fetchDevices = async () => {
    try {
      const r = await fetch(`${apiBase}/api/v1/devices/status`, { cache: 'no-store' });
      if (r.ok) {
        const d = await r.json();
        setDevices(d.devices || []);
      }
    } catch {
      // offline
    }
  };

  useEffect(() => {
    fetchDevices();
    const timer = setInterval(fetchDevices, 5000);
    return () => clearInterval(timer);
  }, []);

  const handleGateAction = async (gate: 'entry' | 'exit', action: 'open' | 'close') => {
    setIsLoading(true);
    setSuccessMsg('');
    try {
      const endpoint = action === 'open' ? 'manual-open' : 'manual-close';
      const r = await fetch(`${apiBase}/api/v1/gate/${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ gate }),
      });
      if (r.ok) {
        const d = await r.json();
        const verb = action === 'open' ? 'ochildi' : 'yopildi';
        setSuccessMsg(
          d.hardware_reached
            ? `${gate.toUpperCase()} shlagbaumi ${verb}!`
            : `${gate.toUpperCase()} (${verb}) buyrug'i yuborildi.`
        );
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-8">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="px-3 py-1 rounded-full bg-rose-500/10 text-rose-400 border border-rose-500/20 text-xs font-bold uppercase tracking-wider">
                Emergency & Hardware
              </span>
              <h2 className="text-2xl font-bold text-white tracking-tight">Qurilmalar Holati va Shlagbaum Nazorati</h2>
            </div>
            <p className="text-sm text-slate-400 mt-1">ESP8266 Hub va ESP32-CAM shlagbaumlarini masofadan ochish hamda tarmoq diagnostikasi</p>
          </div>
          <button
            onClick={fetchDevices}
            className="px-4 py-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:bg-slate-800 text-xs font-bold text-slate-200 flex items-center gap-2 cursor-pointer"
          >
            <RefreshCw className="w-4 h-4" /> Yangilash
          </button>
        </div>

        {successMsg && (
          <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs font-bold flex items-center gap-2 shadow-lg">
            <CheckCircle2 className="w-5 h-5" /> {successMsg}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          <div className="lg:col-span-2 bg-slate-900 rounded-3xl border border-slate-800 shadow-2xl p-8 flex flex-col justify-between space-y-6">
            <div>
              <h3 className="text-xl font-bold text-white">Shlagbaumlarni Masofadan Ochish</h3>
              <p className="text-xs text-slate-400 mt-1">FastAPI backend orqali ESP32-CAM va ESP8266 Hub ga to&apos;g&apos;ridan-to&apos;g&apos;ri signal yuborish</p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-4">
              <button
                onClick={() => handleGateAction('entry', 'open')}
                disabled={isLoading}
                className="py-4 bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold rounded-2xl text-sm transition-all shadow-lg shadow-emerald-500/20 cursor-pointer disabled:opacity-50 flex items-center justify-center gap-2"
              >
                <Unlock className="w-5 h-5" /> Kirish Shlagbaumini Ochish
              </button>
              <button
                onClick={() => handleGateAction('entry', 'close')}
                disabled={isLoading}
                className="py-4 bg-rose-600 hover:bg-rose-500 text-white font-bold rounded-2xl text-sm transition-all shadow-lg shadow-rose-600/20 cursor-pointer disabled:opacity-50 flex items-center justify-center gap-2"
              >
                <Lock className="w-5 h-5" /> Kirish Shlagbaumini Yopish
              </button>
              <button
                onClick={() => handleGateAction('exit', 'open')}
                disabled={isLoading}
                className="py-4 bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold rounded-2xl text-sm transition-all shadow-lg shadow-cyan-500/20 cursor-pointer disabled:opacity-50 flex items-center justify-center gap-2"
              >
                <Unlock className="w-5 h-5" /> Chiqish Shlagbaumini Ochish
              </button>
              <button
                onClick={() => handleGateAction('exit', 'close')}
                disabled={isLoading}
                className="py-4 bg-slate-800 hover:bg-slate-700 text-white border border-slate-700 font-bold rounded-2xl text-sm transition-all cursor-pointer disabled:opacity-50 flex items-center justify-center gap-2"
              >
                <Lock className="w-5 h-5" /> Chiqish Shlagbaumini Yopish
              </button>
            </div>
          </div>

          <div className="bg-slate-900 rounded-3xl border border-slate-800 shadow-xl p-6 flex flex-col">
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-bold text-white text-base">IoT Qurilmalar Holati</h3>
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse"></span>
            </div>

            <div className="space-y-3 flex-1">
              {devices.map((dev) => (
                <div
                  key={dev.id}
                  className={`p-4 rounded-2xl border ${
                    dev.online ? 'bg-emerald-500/5 border-emerald-500/20' : 'bg-rose-500/5 border-rose-500/20'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-xs text-white flex items-center gap-2">
                      {dev.online ? <Wifi className="w-4 h-4 text-emerald-400" /> : <WifiOff className="w-4 h-4 text-rose-400" />}
                      {dev.name}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        dev.online ? 'bg-emerald-500/20 text-emerald-400' : 'bg-rose-500/20 text-rose-400'
                      }`}
                    >
                      {dev.online ? 'ONLINE' : 'OFFLINE'}
                    </span>
                  </div>
                  {dev.info?.rssi !== undefined && (
                    <p className="text-[11px] text-slate-400 mt-1.5 font-mono">
                      RSSI: {dev.info.rssi} dBm | Uptime: {dev.info.up}s
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
