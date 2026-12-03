import { useEffect, useMemo, useRef } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import { createStudioEnvTexture } from './studioMaterials';

function isLowPowerDevice() {
  return (navigator.hardwareConcurrency || 8) <= 4 || (navigator.deviceMemory || 8) <= 4;
}

function StudioEnvironment({ mode }) {
  const envTex = useMemo(() => createStudioEnvTexture(mode), [mode]);

  useEffect(() => () => {
    envTex?.dispose();
  }, [envTex]);

  return envTex ? <primitive object={envTex} attach="environment" /> : null;
}

function FirstFrame({ onReady }) {
  const frame = useRef(null);
  const notified = useRef(false);
  useEffect(() => () => {
    if (frame.current != null) cancelAnimationFrame(frame.current);
    notified.current = false;
  }, []);
  useFrame(() => {
    if (notified.current || !onReady) return;
    notified.current = true;
    frame.current = requestAnimationFrame(onReady);
  });
  return null;
}

export default function SceneCanvas({ camera, orthographic = false, lighting = 'light-studio', paused, onReady, children }) {
  const lowPower = isLowPowerDevice();
  const isCinematicDark = lighting === 'cinematic';

  return (
    <Canvas
      camera={camera}
      orthographic={orthographic}
      dpr={[1, lowPower ? 1 : 1.5]}
      frameloop={paused ? 'demand' : 'always'}
      gl={{
        alpha: true,
        antialias: !lowPower,
        powerPreference: 'low-power',
        toneMapping: THREE.ACESFilmicToneMapping,
        toneMappingExposure: isCinematicDark ? 1.08 : 0.98,
      }}
      onCreated={({ gl }) => {
        if (!isCinematicDark) {
          gl.setClearColor(0x000000, 0);
        }
      }}
    >
      {isCinematicDark && <color attach="background" args={['#0B1228']} />}
      {isCinematicDark
        ? <fogExp2 attach="fog" args={['#0B1228', 0.045]} />
        : <fogExp2 attach="fog" args={['#F5F7FF', 0.025]} />}

      <StudioEnvironment mode={isCinematicDark ? 'cinematic' : 'studio'} />

      <ambientLight intensity={isCinematicDark ? 0.34 : 0.62} color={isCinematicDark ? '#C7D2FE' : '#F8FAFC'} />
      <hemisphereLight
        args={[
          isCinematicDark ? '#E0E7FF' : '#FFFFFF',
          isCinematicDark ? '#0B1228' : '#CBD5E1',
          isCinematicDark ? 0.48 : 0.58,
        ]}
      />
      {/* Key light */}
      <directionalLight position={[5.2, 7.2, 5.5]} intensity={isCinematicDark ? 2.25 : 2.1} color="#FFFFFF" />
      {/* Cool blue/indigo rim light */}
      <directionalLight position={[-5.4, 3.6, -4.5]} intensity={isCinematicDark ? 1.85 : 1.4} color={isCinematicDark ? '#38BDF8' : '#4F46E5'} />
      {/* Restrained cyan accent light */}
      <directionalLight position={[0.5, 2.2, -6.2]} intensity={isCinematicDark ? 1.05 : 0.85} color={isCinematicDark ? '#6366F1' : '#06B6D4'} />

      {children}
      <FirstFrame onReady={onReady} />
    </Canvas>
  );
}
