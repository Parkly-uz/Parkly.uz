'use client';

import React from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Text } from '@react-three/drei';
import { ParkingSlot3D, Slot3DData } from './ParkingSlot3D';

interface Parking3DSceneProps {
  slots: Slot3DData[];
  selectedFloor?: number | null;
  selectedSlot: Slot3DData | null;
  onSelectSlot: (slot: Slot3DData) => void;
}

export default function Parking3DScene({
  slots,
  selectedSlot,
  onSelectSlot,
}: Parking3DSceneProps) {
  return (
    <Canvas
      camera={{ position: [0, 12, 15], fov: 45 }}
      className="w-full h-full bg-slate-950 rounded-3xl"
    >
      <ambientLight intensity={0.85} />
      <directionalLight position={[12, 22, 15]} intensity={1.4} />
      <pointLight position={[-12, 8, -10]} intensity={0.5} />

      <group position={[0, -0.5, 0]}>
        {/* Single-floor base slab */}
        <mesh position={[0, -0.2, 0]}>
          <boxGeometry args={[17, 0.2, 12]} />
          <meshStandardMaterial color="#1E293B" roughness={0.7} metalness={0.2} />
        </mesh>

        {/* Central driving lane between A01-A05 and B01-B05 */}
        <mesh position={[0, -0.09, 0]}>
          <boxGeometry args={[16.5, 0.02, 2.4]} />
          <meshStandardMaterial color="#0F172A" roughness={0.9} />
        </mesh>

        {/* Zone labels */}
        <Text position={[-7.6, 0.4, -5.2]} fontSize={0.45} color="#38BDF8" anchorX="left">
          1-QAVAT • A-ZONA (A01 - A05)
        </Text>
        <Text position={[-7.6, 0.4, 5.2]} fontSize={0.45} color="#34D399" anchorX="left">
          B-ZONA (B01 - B05)
        </Text>

        {/* Slots A01-A05 & B01-B05 */}
        {slots.map((slot) => (
          <ParkingSlot3D
            key={slot.id}
            slot={slot}
            isSelected={selectedSlot?.id === slot.id}
            onSelect={onSelectSlot}
          />
        ))}
      </group>

      <OrbitControls makeDefault enablePan={true} enableZoom={true} enableRotate={true} maxPolarAngle={Math.PI / 2.1} />
    </Canvas>
  );
}
