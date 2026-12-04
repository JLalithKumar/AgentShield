import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import SceneCanvas from './SceneCanvas';

/**
 * Evidence-Controlled Release Checkpoint (Horizontal 3D pipeline).
 * Left: Candidate Agent Module -> Center: Policy Enforcement Checkpoint -> Right: Approved Active Environment.
 * Zero shield geometry; barrier state reflects actual backend release verdict & promotion status.
 */
function GatePipeline({ color, promoted, paused }) {
  const viewportWidth = useThree(state => state.viewport.width);
  const packetRef = useRef(null);
  const elapsed = useRef(0);

  const resources = useMemo(() => {
    const deckGeo = new THREE.BoxGeometry(7.2, 0.08, 2.0);
    const trackGeo = new THREE.BoxGeometry(5.6, 0.04, 0.14);
    const moduleGeo = new THREE.BoxGeometry(0.95, 0.42, 0.85);
    const pillarGeo = new THREE.BoxGeometry(0.16, 1.15, 0.2);
    const barrierGeo = new THREE.BoxGeometry(0.12, 0.72, 1.25);
    const headerGeo = new THREE.BoxGeometry(0.45, 0.12, 1.5);
    const packetGeo = new THREE.BoxGeometry(0.24, 0.24, 0.24);

    const deckMat = new THREE.MeshPhysicalMaterial({ color: '#1E293B', roughness: 0.28, metalness: 0.72, clearcoat: 0.5 });
    const trackMat = new THREE.MeshPhysicalMaterial({ color: '#94A3B8', roughness: 0.22, metalness: 0.85, clearcoat: 0.45 });
    const candidateMat = new THREE.MeshPhysicalMaterial({ color: '#334155', roughness: 0.24, metalness: 0.65, clearcoat: 0.6 });
    const pillarMat = new THREE.MeshPhysicalMaterial({ color: '#94A3B8', roughness: 0.2, metalness: 0.82, clearcoat: 0.55 });

    return {
      geos: [deckGeo, trackGeo, moduleGeo, pillarGeo, barrierGeo, headerGeo, packetGeo],
      mats: [deckMat, trackMat, candidateMat, pillarMat],
      deckGeo, trackGeo, moduleGeo, pillarGeo, barrierGeo, headerGeo, packetGeo,
      deckMat, trackMat, candidateMat, pillarMat,
    };
  }, []);

  useEffect(() => () => {
    resources.geos.forEach(g => g.dispose());
    resources.mats.forEach(m => m.dispose());
  }, [resources]);

  useFrame((_, delta) => {
    if (paused || !packetRef.current) return;
    elapsed.current = Math.min(1.6, elapsed.current + Math.min(delta, 0.06));
    const progress = 1 - (1 - elapsed.current / 1.6) ** 2;
    packetRef.current.position.x = -2.6 + (promoted ? 5.2 : 2.0) * progress;
    packetRef.current.rotation.y = elapsed.current * 1.1;
  });

  return (
    <group scale={Math.min(1, viewportWidth / 7.4)}>
      {/* Pipeline base deck & track */}
      <mesh geometry={resources.deckGeo} material={resources.deckMat} position={[0, -0.45, 0]} />
      <mesh geometry={resources.trackGeo} material={resources.trackMat} position={[0, -0.36, 0]} />

      {/* Left: Candidate Agent Module */}
      <mesh geometry={resources.moduleGeo} material={resources.candidateMat} position={[-2.6, -0.2, 0]} />

      {/* Right: Approved Active Environment */}
      <mesh position={[2.6, -0.2, 0]} geometry={resources.moduleGeo}>
        <meshStandardMaterial color={promoted ? color : '#CBD5E1'} roughness={0.38} metalness={0.1} />
      </mesh>

      {/* Center: Layered Policy Enforcement Checkpoint */}
      <group position={[0, 0, 0]}>
        <mesh geometry={resources.pillarGeo} material={resources.pillarMat} position={[0, 0.14, -0.62]} />
        <mesh geometry={resources.pillarGeo} material={resources.pillarMat} position={[0, 0.14, 0.62]} />
        <mesh geometry={resources.headerGeo} material={resources.pillarMat} position={[0, 0.72, 0]} />
        <mesh geometry={resources.barrierGeo} position={[0, promoted ? 0.42 : 0.06, 0]}>
          <meshPhysicalMaterial
            color={color}
            transparent
            opacity={promoted ? 0.25 : 0.62}
            roughness={0.22}
            metalness={0.12}
            depthWrite={false}
          />
        </mesh>
      </group>

      {/* Candidate verification packet */}
      <mesh ref={packetRef} geometry={resources.packetGeo} position={[-2.6, -0.08, 0]}>
        <meshStandardMaterial color={color} roughness={0.25} metalness={0.2} />
      </mesh>
    </group>
  );
}

export default function ReleaseGateScene({ color, promoted, paused, onReady }) {
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    if (paused || settled) return undefined;
    const timer = setTimeout(() => setSettled(true), 1950);
    return () => clearTimeout(timer);
  }, [paused, settled]);
  return (
    <SceneCanvas camera={{ position: [0, 0.55, 5.6], fov: 32 }} lighting="light-studio" paused={paused || settled} onReady={onReady}>
      <GatePipeline color={color} promoted={promoted} paused={paused || settled} />
    </SceneCanvas>
  );
}
