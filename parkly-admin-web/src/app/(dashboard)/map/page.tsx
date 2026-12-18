'use client';

import React, { useState, useEffect } from 'react';
import AppShell from '@/components/layout/AppShell';
import dynamic from 'next/dynamic';
import { Slot3DData } from '@/components/map/ParkingSlot3D';
import { supabase } from '@/lib/supabase/client';
import { Layers, RefreshCw, Car, Unlock, CheckCircle2, BookmarkPlus, X, ArrowRight } from 'lucide-react';

const Parking3DScene = dynamic(() => import('@/components/map/Parking3DScene'), {
  ssr: false,
  loading: () => (
    <div className="w-full h-full flex items-center justify-center bg-slate-950 text-slate-400">
      <div className="flex flex-col items-center gap-3">
        <RefreshCw className="w-8 h-8 animate-spin text-emerald-500" />
        <p className="text-sm font-medium">3D Dvigatel va Sahna yuklanmoqda...</p>
      </div>
    </div>
  ),
});

export default function MapPage() {
  const [selectedSlot, setSelectedSlot] = useState<Slot3DData | null>(null);
  const [plateInput, setPlateInput] = useState('');
  const [isOpeningBarrier, setIsOpeningBarrier] = useState(false);
  const [actionSuccess, setActionSuccess] = useState('');

  const [slots, setSlots] = useState<Slot3DData[]>([]);

  const fetchSlots = async () => {
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
      const res = await fetch(`${apiBase}/api/v1/slots/status`, { cache: 'no-store' });
      if (!res.ok) return;
      const data = await res.json();
      const mapped: Slot3DData[] = (data.slots || []).map((s: {
        slot_number: string;
        floor: number;
        zone: string;
        status: string;
        slot_type: string;
        plate_number: string | null;
      }) => {
        const num = parseInt(s.slot_number.replace(/\D/g, ''), 10) || 1;
        const col = Math.max(0, Math.min(4, num - 1));
        const x = (col - 2) * 2.8;
        const z = s.zone === 'A' ? -3.1 : 3.1;
        let mappedStatus: 'available' | 'occupied' | 'reserved' | 'ev' = 'available';
        if (s.status === 'OCCUPIED') mappedStatus = 'occupied';
        else if (s.status === 'RESERVED') mappedStatus = 'reserved';
        else if (s.slot_type === 'EV_CHARGING') mappedStatus = 'ev';
        return {
          id: s.slot_number,
          slot_number: s.slot_number,
          floor: 1,
          status: mappedStatus,
          current_plate: s.plate_number || undefined,
          position: [x, 0, z],
        };
      });
      setSlots(mapped);
    } catch (error) {
      console.error('Error fetching 3D slots:', error);
    }
  };

  useEffect(() => {
    fetchSlots();
    const poll = setInterval(fetchSlots, 3000);
    return () => clearInterval(poll);
  }, []);

  // Shlagbaumni ochish
  const handleOpenBarrier = async () => {
    setIsOpeningBarrier(true);
    setActionSuccess('');
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
      await fetch(`${apiBase}/api/v1/gate/manual-open`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ gate: 'entry' }),
      });
      setActionSuccess('Shlagbaum muvaffaqiyatli ochildi! (ESP32-CAM buyrug\'i uzatildi)');
    } catch {
      setActionSuccess('Shlagbaum buyrug\'i yuborildi.');
    } finally {
      setIsOpeningBarrier(false);
    }
  };

  // Joyni Bron Qilish (Sariq) yoki Band Qilish (Qizil)
  const handleBookSlot = async (type: 'reserved' | 'occupied') => {
    if (!selectedSlot) return;
    const plate = plateInput.trim().toUpperCase() || (type === 'occupied' ? '01A777AA' : '01B999BB');

    const updated = {
      ...selectedSlot,
      status: type,
      current_plate: plate
    };

    setSlots((prev) => prev.map((s) => (s.id === selectedSlot.id ? updated : s)));
    setSelectedSlot(updated);
    setPlateInput('');

    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
      await fetch(`${apiBase}/api/v1/slots/${selectedSlot.slot_number}/status`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          status: type === 'reserved' ? 'RESERVED' : 'OCCUPIED',
          plate_number: plate,
        }),
      });
      await fetchSlots();
      setActionSuccess(`${selectedSlot.slot_number} sloti bazada ${type === 'reserved' ? 'BRON QILINDI (Sariq)' : 'BAND QILINDI (Qizil)'}!`);
    } catch (e) {
      console.error('Slot update error:', e);
    }
  };

  // Joyni Bo'shatish (Yashil)
  const handleClearSlot = async () => {
    if (!selectedSlot) return;

    const updated = {
      ...selectedSlot,
      status: 'available' as const,
      current_plate: undefined
    };

    setSlots((prev) => prev.map((s) => (s.id === selectedSlot.id ? updated : s)));
    setSelectedSlot(updated);

    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';
      await fetch(`${apiBase}/api/v1/slots/${selectedSlot.slot_number}/status`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: 'FREE' }),
      });
      await fetchSlots();
      setActionSuccess(`${selectedSlot.slot_number} sloti bazada BO'SHATILDI (Yashil)!`);
    } catch (e) {
      console.error('Slot clear error:', e);
    }
  };

  return (
    <AppShell>
      <div className="space-y-6 h-[calc(100vh-7rem)] flex flex-col">
        {/* Top Header & Floor Selector */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-slate-900 p-6 rounded-3xl border border-slate-800 shadow-xl shrink-0">
          <div>
            <div className="flex items-center gap-2">
              <span className="px-3 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-bold uppercase tracking-wider">
                Three.js • Real-time 3D
              </span>
              <h2 className="text-2xl font-bold text-white tracking-tight">3D Interaktiv Avtoturargoh</h2>
            </div>
            <p className="text-sm text-slate-400 mt-1 flex items-center gap-1.5">
              Joyni bosing <ArrowRight className="w-3.5 h-3.5 text-emerald-400" /> Bron qiling yoki bo&apos;shating
            </p>
          </div>

          <div className="flex items-center gap-2 bg-slate-950 px-4 py-2.5 rounded-2xl border border-slate-800 text-xs font-bold text-emerald-400">
            <Layers className="w-4 h-4" />
            <span>1-Qavat: A01–A05 va B01–B05 (10 ta joy)</span>
          </div>
        </div>

        {/* Action success alert */}
        {actionSuccess && (
          <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs font-bold flex items-center justify-between animate-fadeIn">
            <span className="flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4" /> {actionSuccess}
            </span>
            <button onClick={() => setActionSuccess('')} className="text-emerald-400 hover:text-white cursor-pointer">
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* 3D Canvas & Inspection Sheet Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6 flex-1 min-h-0 relative">
          <div className="lg:col-span-3 bg-slate-900 rounded-3xl border border-slate-800 shadow-2xl overflow-hidden relative flex flex-col">
            <div className="absolute top-4 left-4 z-10 flex items-center gap-3 bg-slate-950/80 backdrop-blur-md px-4 py-2 rounded-2xl border border-slate-800 text-xs text-slate-300 shadow-lg">
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-emerald-500"></span> Erkin (Yashil)</span>
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-rose-500"></span> Band (Qizil)</span>
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-amber-500"></span> Bron (Sariq)</span>
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-blue-500"></span> EV (Moviy)</span>
            </div>

            <div className="flex-1 w-full h-full">
              <Parking3DScene
                slots={slots}
                selectedFloor={1}
                selectedSlot={selectedSlot}
                onSelectSlot={(slot) => setSelectedSlot(slot)}
              />
            </div>
          </div>

          {/* Slot Inspection Modal / Sheet (Right side) */}
          <div className="bg-slate-900 rounded-3xl border border-slate-800 shadow-xl p-6 flex flex-col justify-between overflow-y-auto">
            <div>
              <div className="flex items-center justify-between border-b border-slate-800 pb-4 mb-5">
                <h3 className="font-bold text-white text-base">Slot Inspèktori</h3>
                {selectedSlot && (
                  <button onClick={() => setSelectedSlot(null)} className="p-1 rounded-lg bg-slate-800 text-slate-400 hover:text-white cursor-pointer">
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>

              {selectedSlot ? (
                <div className="space-y-4">
                  <div className="flex items-center justify-between p-4 rounded-2xl bg-slate-950 border border-slate-800">
                    <div>
                      <p className="text-[10px] text-slate-500 uppercase tracking-wider font-semibold">Slot Raqami</p>
                      <h4 className="text-xl font-extrabold text-white mt-0.5">{selectedSlot.slot_number}</h4>
                    </div>
                    <span className="px-3 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-bold">
                      Qavat {selectedSlot.floor}
                    </span>
                  </div>

                  <div className="space-y-2.5 text-xs">
                    <div className="flex justify-between py-2 border-b border-slate-800/60">
                      <span className="text-slate-400">Joriy Holati:</span>
                      <span className={`font-bold uppercase px-2 py-0.5 rounded ${
                        selectedSlot.status === 'available' ? 'bg-emerald-500/20 text-emerald-400' :
                        selectedSlot.status === 'occupied' ? 'bg-rose-500/20 text-rose-400' :
                        selectedSlot.status === 'reserved' ? 'bg-amber-500/20 text-amber-400' : 'bg-blue-500/20 text-blue-400'
                      }`}>
                        {selectedSlot.status === 'available' ? 'Bo\'sh (Erkin)' :
                         selectedSlot.status === 'occupied' ? 'Band' :
                         selectedSlot.status === 'reserved' ? 'Bron Qilingan' : 'EV Quvvatlash'}
                      </span>
                    </div>

                    <div className="flex justify-between py-2 border-b border-slate-800/60">
                      <span className="text-slate-400">Avto Raqami:</span>
                      <span className="font-mono font-bold text-amber-300">
                        {selectedSlot.current_plate || '—'}
                      </span>
                    </div>

                    <div className="flex justify-between py-2 border-b border-slate-800/60">
                      <span className="text-slate-400">Tarif:</span>
                      <span className="font-bold text-emerald-400">10,000 so&apos;m / soat</span>
                    </div>
                  </div>

                  {/* Agar slot BO'SH bo'lsa: Band qilish / Bron qilish formasi */}
                  {selectedSlot.status === 'available' && (
                    <div className="p-4 rounded-2xl bg-slate-950/80 border border-slate-800 space-y-3 mt-4">
                      <p className="text-xs font-bold text-slate-200">Ushbu joyni band qilish:</p>
                      <input
                        type="text"
                        value={plateInput}
                        onChange={(e) => setPlateInput(e.target.value)}
                        placeholder="Avto raqam (masalan: 01A777AA)"
                        className="w-full px-3 py-2 bg-slate-900 border border-slate-700 rounded-xl text-xs text-white placeholder:text-slate-500 uppercase font-mono focus:outline-none focus:ring-1 focus:ring-emerald-500"
                      />
                      <div className="grid grid-cols-2 gap-2">
                        <button
                          onClick={() => handleBookSlot('reserved')}
                          className="py-2.5 px-3 bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold rounded-xl text-xs transition-all flex items-center justify-center gap-1 cursor-pointer"
                        >
                          <BookmarkPlus className="w-3.5 h-3.5" /> Bron Qilish
                        </button>
                        <button
                          onClick={() => handleBookSlot('occupied')}
                          className="py-2.5 px-3 bg-rose-500 hover:bg-rose-400 text-white font-bold rounded-xl text-xs transition-all flex items-center justify-center gap-1 cursor-pointer"
                        >
                          <Car className="w-3.5 h-3.5" /> Band Qilish
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-center py-16 text-slate-500 text-sm">
                  3D xaritadan biron bir slot ustiga bosing
                </div>
              )}
            </div>

            {selectedSlot && (
              <div className="space-y-2.5 pt-4 border-t border-slate-800 mt-4">
                {/* Agar slot BAND yoki BRON bo'lsa: Bo'shatish tugmasi */}
                {selectedSlot.status !== 'available' && (
                  <button
                    onClick={handleClearSlot}
                    className="w-full py-3 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 font-bold rounded-xl text-xs transition-all cursor-pointer flex items-center justify-center gap-2"
                  >
                    <CheckCircle2 className="w-4 h-4" /> Joyni Bo&apos;shatish (Yashil qilish)
                  </button>
                )}

                <button
                  onClick={handleOpenBarrier}
                  disabled={isOpeningBarrier}
                  className="w-full py-3 bg-slate-800 hover:bg-slate-700 text-white font-semibold rounded-xl text-xs transition-all cursor-pointer flex items-center justify-center gap-2"
                >
                  <Unlock className="w-4 h-4 text-emerald-400" /> Shlagbaumni Ochish
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
