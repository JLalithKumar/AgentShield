import { useEffect, useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import SceneCanvas from '../scenes/SceneCanvas';
import { buildShieldShape } from '../scenes/shieldGeometry';
import { createContactShadowTexture, createTechGridShader } from '../scenes/studioMaterials';

/**
 * Light-Themed AI Guardian (Three.js scene for Authentication).
 * Sculpted white ceramic robot body with sky-blue AgentShield chest emblem,
 * glossy dark visor with blinking cyan eyes, illuminated circular brushed-silver
 * & lavender-blue pedestal, and translucent glass protective enclosure.
 */
function AIGuardianAssembly({ pointerRef, paused }) {
  const floorMeshRef = useRef(null);
  const bodyGroupRef = useRef(null);
  const headGroupRef = useRef(null);
  const leftEyeRef = useRef(null);
  const rightEyeRef = useRef(null);
  const pulseRingMatRef = useRef(null);
  const clockRef = useRef(0);
  const introRef = useRef(0);

  const resources = useMemo(() => {
    const shadowTex = createContactShadowTexture(false);
    const floorShader = createTechGridShader('#6366F1', '#06B6D4', 0.13);

    const torsoPoints = [
      new THREE.Vector2(0.01, -0.62),
      new THREE.Vector2(0.42, -0.58),
      new THREE.Vector2(0.60, -0.26),
      new THREE.Vector2(0.58, 0.08),
      new THREE.Vector2(0.40, 0.25),
      new THREE.Vector2(0.24, 0.32),
      new THREE.Vector2(0.01, 0.32),
    ];
    const torsoGeo = new THREE.LatheGeometry(torsoPoints, 48);
    const collarGeo = new THREE.TorusGeometry(0.25, 0.045, 16, 40);
    collarGeo.rotateX(Math.PI / 2);

    const headGeo = new THREE.SphereGeometry(0.55, 44, 34);
    const visorGeo = new THREE.SphereGeometry(0.48, 40, 30);
    const seamBandGeo = new THREE.TorusGeometry(0.54, 0.012, 10, 48);
    seamBandGeo.rotateY(Math.PI / 2);
    const earPodGeo = new THREE.CylinderGeometry(0.13, 0.13, 0.15, 28);
    earPodGeo.rotateZ(Math.PI / 2);
    const earAccentGeo = new THREE.TorusGeometry(0.11, 0.018, 10, 24);
    earAccentGeo.rotateY(Math.PI / 2);
    const eyeGeo = new THREE.CapsuleGeometry(0.048, 0.072, 10, 18);

    const emblemGeo = new THREE.ExtrudeGeometry(buildShieldShape(0.20), {
      depth: 0.025, bevelEnabled: true, bevelThickness: 0.008, bevelSize: 0.008, bevelSegments: 3, curveSegments: 14,
    });
    emblemGeo.center();

    // Brushed silver & luminous lavender-blue circular platform + enclosure
    const pedestalBaseGeo = new THREE.CylinderGeometry(1.26, 1.38, 0.14, 56);
    const pedestalInnerGeo = new THREE.CylinderGeometry(1.06, 1.12, 0.06, 48);
    const pedestalRimGeo = new THREE.TorusGeometry(1.16, 0.032, 14, 64);
    pedestalRimGeo.rotateX(Math.PI / 2);
    const glassArcGeo = new THREE.CylinderGeometry(1.28, 1.28, 2.15, 48, 1, true, Math.PI * 0.56, Math.PI * 0.88);
    const glassTopRimGeo = new THREE.TorusGeometry(1.28, 0.014, 10, 56, Math.PI * 0.88);
    glassTopRimGeo.rotateX(Math.PI / 2);
    glassTopRimGeo.rotateZ(-Math.PI * 0.06);
    const floorGridGeo = new THREE.PlaneGeometry(7.2, 7.2);
    floorGridGeo.rotateX(-Math.PI / 2);
    const shadowGeo = new THREE.PlaneGeometry(3.7, 3.7);
    shadowGeo.rotateX(-Math.PI / 2);

    const ceramicMat = new THREE.MeshPhysicalMaterial({
      color: '#FFFFFF',
      roughness: 0.15,
      metalness: 0.04,
      clearcoat: 1.0,
      clearcoatRoughness: 0.07,
    });
    const collarTrimMat = new THREE.MeshPhysicalMaterial({
      color: '#93C5FD',
      emissive: '#3B82F6',
      emissiveIntensity: 0.22,
      metalness: 0.45,
      roughness: 0.22,
      clearcoat: 0.65,
    });
    const subtleSeamMat = new THREE.MeshPhysicalMaterial({
      color: '#94A3B8',
      metalness: 0.65,
      roughness: 0.26,
    });
    const silverMat = new THREE.MeshPhysicalMaterial({
      color: '#CBD5E1',
      metalness: 0.88,
      roughness: 0.18,
      clearcoat: 0.55,
    });
    const platformInnerMat = new THREE.MeshPhysicalMaterial({
      color: '#EEF2FF',
      emissive: '#818CF8',
      emissiveIntensity: 0.22,
      roughness: 0.18,
      clearcoat: 0.9,
    });
    const visorMat = new THREE.MeshPhysicalMaterial({
      color: '#0F172A',
      roughness: 0.04,
      metalness: 0.22,
      clearcoat: 1.0,
      clearcoatRoughness: 0.03,
    });
    const eyeMat = new THREE.MeshStandardMaterial({
      color: '#38BDF8',
      emissive: '#06B6D4',
      emissiveIntensity: 1.1,
      roughness: 0.12,
    });
    const emblemMat = new THREE.MeshStandardMaterial({
      color: '#7DD3FC',
      emissive: '#38BDF8',
      emissiveIntensity: 0.65,
      roughness: 0.16,
    });
    const enclosureMat = new THREE.MeshPhysicalMaterial({
      color: '#DBEAFE',
      transparent: true,
      opacity: 0.22,
      roughness: 0.05,
      metalness: 0.04,
      clearcoat: 1.0,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const shadowMat = new THREE.MeshBasicMaterial({
      map: shadowTex,
      transparent: true,
      opacity: 0.54,
      depthWrite: false,
    });

    return {
      shadowTex,
      floorShader,
      geos: [
        torsoGeo, collarGeo, headGeo, visorGeo, seamBandGeo,
        earPodGeo, earAccentGeo, eyeGeo, emblemGeo, pedestalBaseGeo, pedestalInnerGeo,
        pedestalRimGeo, glassArcGeo, glassTopRimGeo, floorGridGeo, shadowGeo,
      ],
      mats: [
        ceramicMat, collarTrimMat, subtleSeamMat, silverMat, platformInnerMat,
        visorMat, eyeMat, emblemMat, enclosureMat, shadowMat, floorShader,
      ],
      torsoGeo, collarGeo, headGeo, visorGeo, seamBandGeo,
      earPodGeo, earAccentGeo, eyeGeo, emblemGeo, pedestalBaseGeo, pedestalInnerGeo,
      pedestalRimGeo, glassArcGeo, glassTopRimGeo, floorGridGeo, shadowGeo,
      ceramicMat, collarTrimMat, subtleSeamMat, silverMat, platformInnerMat,
      visorMat, eyeMat, emblemMat, enclosureMat, shadowMat,
    };
  }, []);

  useEffect(() => () => {
    resources.geos.forEach(g => g.dispose());
    resources.mats.forEach(m => m.dispose());
    resources.shadowTex?.dispose();
  }, [resources]);

  useFrame((_, delta) => {
    if (paused) return;
    const dt = Math.min(delta, 0.05);
    clockRef.current += dt;
    introRef.current = Math.min(1, introRef.current + dt * 1.15);
    const t = clockRef.current;
    const ease = 1 - (1 - introRef.current) ** 3;

    if (floorMeshRef.current?.material?.uniforms?.uTime) {
      floorMeshRef.current.material.uniforms.uTime.value = t;
    }

    if (bodyGroupRef.current) {
      bodyGroupRef.current.position.y = Math.sin(t * 1.4) * 0.042 + (1 - ease) * -0.15;
    }

    if (headGroupRef.current) {
      const targetX = pointerRef?.current?.active ? pointerRef.current.y * 0.1 : Math.sin(t * 0.65) * 0.03;
      const targetY = pointerRef?.current?.active ? pointerRef.current.x * 0.18 : Math.sin(t * 0.45) * 0.05;
      headGroupRef.current.rotation.x = THREE.MathUtils.lerp(headGroupRef.current.rotation.x, targetX, 0.06);
      headGroupRef.current.rotation.y = THREE.MathUtils.lerp(headGroupRef.current.rotation.y, targetY, 0.06);
    }

    const blinkCycle = t % 3.8;
    const blinkScale = blinkCycle > 3.64 ? Math.max(0.12, Math.abs(Math.cos((blinkCycle - 3.64) * Math.PI / 0.16))) : 1;
    if (leftEyeRef.current && rightEyeRef.current) {
      leftEyeRef.current.scale.y = blinkScale;
      rightEyeRef.current.scale.y = blinkScale;
    }

    if (pulseRingMatRef.current) {
      pulseRingMatRef.current.emissiveIntensity = 0.65 + 0.45 * Math.max(0, Math.sin(t * 1.5));
    }
  });

  return (
    <group position={[0, -0.24, 0]}>
      <mesh ref={floorMeshRef} geometry={resources.floorGridGeo} material={resources.floorShader} position={[0, -0.94, 0]} />
      <mesh geometry={resources.shadowGeo} material={resources.shadowMat} position={[0, -0.93, 0]} />

      {/* Illuminated brushed-silver & lavender-blue verification pedestal + enclosure */}
      <mesh geometry={resources.pedestalBaseGeo} material={resources.silverMat} position={[0, -0.86, 0]} />
      <mesh geometry={resources.pedestalInnerGeo} material={resources.platformInnerMat} position={[0, -0.78, 0]} />
      <mesh geometry={resources.pedestalRimGeo} position={[0, -0.74, 0]}>
        <meshStandardMaterial
          ref={pulseRingMatRef}
          color="#60A5FA"
          emissive="#6366F1"
          emissiveIntensity={0.85}
          roughness={0.16}
        />
      </mesh>
      <mesh geometry={resources.glassArcGeo} material={resources.enclosureMat} position={[0, 0.24, 0]} />
      <mesh geometry={resources.glassTopRimGeo} material={resources.enclosureMat} position={[0, 1.31, 0]} />

      {/* AI Guardian Character */}
      <group ref={bodyGroupRef}>
        <mesh geometry={resources.torsoGeo} material={resources.ceramicMat} position={[0, -0.04, 0]} />
        <mesh geometry={resources.collarGeo} material={resources.collarTrimMat} position={[0, 0.28, 0]} />
        <mesh geometry={resources.emblemGeo} material={resources.emblemMat} position={[0, -0.02, 0.56]} />

        <group ref={headGroupRef} position={[0, 0.8, 0]}>
          <mesh geometry={resources.headGeo} material={resources.ceramicMat} scale={[1.12, 0.88, 0.94]} />
          <mesh geometry={resources.seamBandGeo} material={resources.subtleSeamMat} scale={[1.0, 0.89, 0.95]} />
          <mesh geometry={resources.visorGeo} material={resources.visorMat} position={[0, -0.01, 0.13]} scale={[1.05, 0.56, 0.86]} />
          <mesh geometry={resources.earPodGeo} material={resources.silverMat} position={[-0.59, 0, 0]} />
          <mesh geometry={resources.earPodGeo} material={resources.silverMat} position={[0.59, 0, 0]} />
          <mesh geometry={resources.earAccentGeo} material={resources.eyeMat} position={[-0.66, 0, 0]} />
          <mesh geometry={resources.earAccentGeo} material={resources.eyeMat} position={[0.66, 0, 0]} />
          <mesh ref={leftEyeRef} geometry={resources.eyeGeo} material={resources.eyeMat} position={[-0.17, 0.01, 0.52]} />
          <mesh ref={rightEyeRef} geometry={resources.eyeGeo} material={resources.eyeMat} position={[0.17, 0.01, 0.52]} />
        </group>
      </group>
    </group>
  );
}

export default function AuthSecurityScene({ pointerRef, paused, onReady }) {
  return (
    <SceneCanvas camera={{ position: [0, 0.32, 4.65], fov: 34 }} lighting="light-studio" paused={paused} onReady={onReady}>
      <AIGuardianAssembly pointerRef={pointerRef} paused={paused} />
    </SceneCanvas>
  );
}
