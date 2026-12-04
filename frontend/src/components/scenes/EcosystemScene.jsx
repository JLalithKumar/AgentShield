import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import SceneCanvas from './SceneCanvas';
import { buildShieldShape } from './shieldGeometry';
import {
  createCircuitBoardTexture,
  createContactShadowTexture,
  createEnergyPathShader,
  createRoundedRectShape,
  createTechGridShader,
} from './studioMaterials';

const MODULE_SPECS = [
  { id: 'studio', pos: [-2.35, 0.08, -1.1], base: '#766ee6', pulse: '#2563EB', reverse: false },
  { id: 'runtime', pos: [-2.55, 0.08, 0.32], base: '#766ee6', pulse: '#4F46E5', reverse: false },
  { id: 'evidence', pos: [-1.8, 0.08, 1.55], base: '#47c6ae', pulse: '#14B8A6', reverse: false },
  { id: 'evaluation', pos: [1.85, 0.08, -1.25], base: '#46b9d3', pulse: '#06B6D4', reverse: true },
  { id: 'governance', pos: [1.95, 0.08, 1.4], base: '#766ee6', pulse: '#4F46E5', reverse: true },
  { id: 'novabank', pos: [2.68, 0.1, 0.05], base: '#47c6ae', pulse: '#14B8A6', reverse: true },
];

function ProcessorContacts({ material }) {
  const mesh = useRef(null);
  useLayoutEffect(() => {
    const transform = new THREE.Object3D();
    let index = 0;
    for (const side of [-1, 1]) {
      for (const [count, x, y, spacing, size] of [
        [12, side * 1.1, -0.09, 0.145, [0.24, 0.055, 0.06]],
        [7, side * 0.78, 0.59, 0.12, [0.10, 0.012, 0.022]],
      ]) {
        transform.scale.fromArray(size);
        for (let i = 0; i < count; i++) {
          transform.position.set(x, y, (i - (count - 1) / 2) * spacing);
          transform.updateMatrix();
          mesh.current.setMatrixAt(index++, transform.matrix);
        }
      }
    }
    mesh.current.instanceMatrix.needsUpdate = true;
    mesh.current.computeBoundingSphere();
  }, []);
  return <instancedMesh ref={mesh} args={[undefined, material, 38]}><boxGeometry /></instancedMesh>;
}

function IntelligenceCoreAssembly({ pointerRef, paused, selected, onInspect, markers }) {
  const anchor = useMemo(() => new THREE.Vector3(), []);
  const viewportWidth = useThree(state => state.viewport.width);
  const rootRef = useRef(null);
  const gridMeshRef = useRef(null);
  const pathMeshRefs = useRef([]);
  const coreGlassRef = useRef(null);
  const emblemRef = useRef(null);
  const pulseRefs = useRef([]);
  const beaconMatRefs = useRef([]);
  const clockRef = useRef(0);
  const introRef = useRef(0);

  const resources = useMemo(() => {
    const pcbTex = createCircuitBoardTexture('dark');
    const shadowTex = createContactShadowTexture(false);
    const gridShader = createTechGridShader('#6366F1', '#0EA5E9', 0.16);
    const pathShaders = MODULE_SPECS.map(m => createEnergyPathShader(m.base, m.pulse, 0.56, m.reverse));

    // Central AI Processing Core geometries
    const outerChassisGeo = new THREE.ExtrudeGeometry(createRoundedRectShape(2.15, 2.15, 0.3), {
      depth: 0.18, bevelEnabled: true, bevelThickness: 0.05, bevelSize: 0.05, bevelSegments: 5,
    });
    outerChassisGeo.rotateX(Math.PI / 2);
    outerChassisGeo.center();

    const frontLedGeo = new THREE.BoxGeometry(1.15, 0.032, 0.045);
    const heatsinkRibGeo = new THREE.BoxGeometry(0.08, 0.14, 1.7);
    const ceramicDeckGeo = new THREE.ExtrudeGeometry(createRoundedRectShape(1.88, 1.88, 0.24), {
      depth: 0.06, bevelEnabled: true, bevelThickness: 0.02, bevelSize: 0.02, bevelSegments: 4,
    });
    ceramicDeckGeo.rotateX(Math.PI / 2);
    ceramicDeckGeo.center();

    const pcbGeo = new THREE.PlaneGeometry(1.72, 1.72);
    pcbGeo.rotateX(-Math.PI / 2);

    const lightChannelGeo = new THREE.ExtrudeGeometry(createRoundedRectShape(1.48, 1.48, 0.18), {
      depth: 0.03, bevelEnabled: true, bevelThickness: 0.01, bevelSize: 0.01, bevelSegments: 3,
    });
    lightChannelGeo.rotateX(Math.PI / 2);
    lightChannelGeo.center();

    const glassPlateGeo = new THREE.ExtrudeGeometry(createRoundedRectShape(1.74, 1.74, 0.22), {
      depth: 0.045, bevelEnabled: true, bevelThickness: 0.015, bevelSize: 0.015, bevelSegments: 4,
    });
    glassPlateGeo.rotateX(Math.PI / 2);
    glassPlateGeo.center();

    const shieldGeo = new THREE.ExtrudeGeometry(buildShieldShape(0.42), {
      depth: 0.045, bevelEnabled: true, bevelThickness: 0.014, bevelSize: 0.014, bevelSegments: 3, curveSegments: 16,
    });
    shieldGeo.rotateX(-Math.PI / 2);
    shieldGeo.center();

    const standoffGeo = new THREE.CylinderGeometry(0.04, 0.04, 0.44, 14);
    const modBaseGeo = new THREE.ExtrudeGeometry(createRoundedRectShape(0.82, 0.65, 0.14), {
      depth: 0.12, bevelEnabled: true, bevelThickness: 0.03, bevelSize: 0.03, bevelSegments: 4,
    });
    modBaseGeo.rotateX(Math.PI / 2);
    modBaseGeo.center();

    const modBladeGeo = new THREE.ExtrudeGeometry(createRoundedRectShape(0.64, 0.46, 0.1), {
      depth: 0.04, bevelEnabled: true, bevelThickness: 0.012, bevelSize: 0.012, bevelSegments: 3,
    });
    modBladeGeo.rotateX(Math.PI / 2);
    modBladeGeo.center();

    const nodeSphereGeo = new THREE.SphereGeometry(0.085, 16, 14);
    const archPillarGeo = new THREE.BoxGeometry(0.09, 0.34, 0.1);
    const archBeamGeo = new THREE.BoxGeometry(0.54, 0.08, 0.1);
    const screenGeo = new THREE.BoxGeometry(0.62, 0.34, 0.05);
    const pulseGeo = new THREE.SphereGeometry(0.05, 14, 12);

    const floorGridGeo = new THREE.PlaneGeometry(11, 8.5);
    floorGridGeo.rotateX(-Math.PI / 2);
    const shadowGeo = new THREE.PlaneGeometry(7.6, 5.2);
    shadowGeo.rotateX(-Math.PI / 2);

    const curves = MODULE_SPECS.map((m) => {
      const start = new THREE.Vector3(m.pos[0], 0.01, m.pos[2]);
      const mid = new THREE.Vector3(m.pos[0] * 0.54, 0.01, m.pos[2] * 0.2);
      const end = new THREE.Vector3(m.pos[0] > 0 ? 0.96 : -0.96, 0.01, 0);
      return new THREE.CatmullRomCurve3([start, mid, end]);
    });
    const tubeGeos = curves.map(c => new THREE.TubeGeometry(c, 32, 0.024, 8, false));

    // Precision-machined brushed graphite chassis, anodized titanium trim, etched PCB & optical glass cover.
    const chassisMetalMat = new THREE.MeshPhysicalMaterial({
      color: '#1E293B',
      metalness: 0.78,
      roughness: 0.24,
      clearcoat: 0.65,
    });
    const silverMat = new THREE.MeshPhysicalMaterial({
      color: '#94A3B8',
      metalness: 0.88,
      roughness: 0.18,
      clearcoat: 0.6,
    });
    const frontLedMat = new THREE.MeshStandardMaterial({
      color: '#38BDF8',
      emissive: '#4F46E5',
      emissiveIntensity: 0.95,
      roughness: 0.14,
    });
    const frostDeckMat = new THREE.MeshPhysicalMaterial({
      color: '#334155',
      metalness: 0.28,
      roughness: 0.26,
      clearcoat: 0.85,
    });
    const indigoAccentMat = new THREE.MeshPhysicalMaterial({
      color: '#6366F1',
      emissive: '#4F46E5',
      emissiveIntensity: 0.3,
      metalness: 0.18,
      roughness: 0.2,
      clearcoat: 0.85,
    });
    const whiteCeramicMat = new THREE.MeshPhysicalMaterial({
      color: '#F8FAFC',
      metalness: 0.06,
      roughness: 0.15,
      clearcoat: 1.0,
    });
    const moduleChassisMat = new THREE.MeshPhysicalMaterial({
      color: '#334155',
      metalness: 0.68,
      roughness: 0.22,
      clearcoat: 0.55,
    });
    const pcbMat = new THREE.MeshPhysicalMaterial({
      map: pcbTex,
      roughness: 0.24,
      metalness: 0.12,
      clearcoat: 0.85,
    });
    const glassMat = new THREE.MeshPhysicalMaterial({
      color: '#BAE6FD',
      transparent: true,
      opacity: 0.32,
      roughness: 0.06,
      metalness: 0.04,
      clearcoat: 1.0,
      depthWrite: false,
    });
    const emblemGlowMat = new THREE.MeshStandardMaterial({
      color: '#38BDF8',
      emissive: '#0EA5E9',
      emissiveIntensity: 0.78,
      roughness: 0.14,
    });
    const channelGlowMat = new THREE.MeshStandardMaterial({
      color: '#4F46E5',
      emissive: '#6366F1',
      emissiveIntensity: 0.45,
      roughness: 0.18,
    });
    const shadowMat = new THREE.MeshBasicMaterial({
      map: shadowTex,
      transparent: true,
      opacity: 0.52,
      depthWrite: false,
    });

    return {
      pcbTex,
      shadowTex,
      gridShader,
      pathShaders,
      curves,
      geos: [
        outerChassisGeo, frontLedGeo, heatsinkRibGeo, ceramicDeckGeo, pcbGeo, lightChannelGeo,
        glassPlateGeo, shieldGeo, standoffGeo, modBaseGeo, modBladeGeo,
        nodeSphereGeo, archPillarGeo, archBeamGeo, screenGeo, pulseGeo,
        floorGridGeo, shadowGeo, ...tubeGeos,
      ],
      mats: [
        chassisMetalMat, silverMat, frontLedMat, frostDeckMat, indigoAccentMat,
        whiteCeramicMat, moduleChassisMat, pcbMat, glassMat, emblemGlowMat,
        channelGlowMat, shadowMat, gridShader, ...pathShaders,
      ],
      outerChassisGeo, frontLedGeo, heatsinkRibGeo, ceramicDeckGeo, pcbGeo, lightChannelGeo,
      glassPlateGeo, shieldGeo, standoffGeo, modBaseGeo, modBladeGeo,
      nodeSphereGeo, archPillarGeo, archBeamGeo, screenGeo, pulseGeo,
      floorGridGeo, shadowGeo, tubeGeos,
      chassisMetalMat, silverMat, frontLedMat, frostDeckMat, indigoAccentMat,
      whiteCeramicMat, moduleChassisMat, pcbMat, glassMat, emblemGlowMat, channelGlowMat, shadowMat,
    };
  }, []);

  useEffect(() => () => {
    resources.geos.forEach(g => g.dispose());
    resources.mats.forEach(m => m.dispose());
    resources.pcbTex?.dispose();
    resources.shadowTex?.dispose();
  }, [resources]);

  useFrame(({ camera }, delta) => {
    if (paused) return;
    const dt = Math.min(delta, 0.05);
    clockRef.current += dt;
    introRef.current = Math.min(1, introRef.current + dt * 1.1);
    const t = clockRef.current;
    const ease = 1 - (1 - introRef.current) ** 3;

    if (gridMeshRef.current?.material?.uniforms?.uTime) {
      gridMeshRef.current.material.uniforms.uTime.value = t;
    }
    pathMeshRefs.current.forEach((mesh) => {
      if (mesh?.material?.uniforms?.uTime) {
        mesh.material.uniforms.uTime.value = t;
      }
    });

    if (rootRef.current) {
      const targetX = pointerRef?.current?.active ? pointerRef.current.y * 0.05 : 0;
      const targetY = pointerRef?.current?.active ? pointerRef.current.x * 0.09 : 0;
      rootRef.current.rotation.x = THREE.MathUtils.lerp(rootRef.current.rotation.x, 0.14 + targetX, 0.05);
      rootRef.current.rotation.y = THREE.MathUtils.lerp(rootRef.current.rotation.y, -0.34 + targetY, 0.05);
      rootRef.current.position.y = -0.16 + (1 - ease) * -0.14;
    }

    if (coreGlassRef.current) {
      coreGlassRef.current.position.y = 0.53 + Math.sin(t * 1.15) * 0.014;
    }
    if (emblemRef.current) {
      emblemRef.current.position.y = 0.57 + Math.sin(t * 1.15) * 0.01;
    }

    rootRef.current.updateWorldMatrix(true, false);
    for (const module of MODULE_SPECS) {
      const label = markers.current[module.id];
      if (!label) continue;
      anchor.fromArray(module.pos).applyMatrix4(rootRef.current.matrixWorld).project(camera);
      const x = ((1 + anchor.x) * 50).toFixed(1) + '%';
      const y = ((1 - anchor.y) * 50).toFixed(1) + '%';
      if (label.style.getPropertyValue('--anchor-x') !== x) label.style.setProperty('--anchor-x', x);
      if (label.style.getPropertyValue('--anchor-y') !== y) label.style.setProperty('--anchor-y', y);
    }
    resources.curves.forEach((curve, idx) => {
      const mesh = pulseRefs.current[idx];
      if (mesh) {
        const progress = ((t * 0.18) + idx * 0.17) % 1;
        const point = curve.getPointAt(MODULE_SPECS[idx].reverse ? 1 - progress : progress);
        mesh.position.copy(point);
        mesh.position.y += 0.03;
      }
      const mat = beaconMatRefs.current[idx];
      if (mat) {
        mat.emissiveIntensity = 0.24 + 0.38 * Math.max(0, Math.sin(t * 1.65 - idx * 0.85));
      }
    });
  });

  const sceneScale = Math.min(0.92, viewportWidth / 7.6);

  return (
    <group ref={rootRef} scale={sceneScale} rotation={[0.14, -0.34, 0]} position={[0, -0.16, 0]}>
      <mesh ref={gridMeshRef} geometry={resources.floorGridGeo} material={resources.gridShader} position={[0, -0.18, 0]} />
      <mesh geometry={resources.shadowGeo} material={resources.shadowMat} position={[0, -0.17, 0]} />

      {/* Central Enterprise Intelligence Core */}
      <group>
        <ProcessorContacts material={resources.silverMat} />
        <mesh geometry={resources.outerChassisGeo} material={resources.chassisMetalMat} position={[0, -0.02, 0]} />
        <mesh geometry={resources.frontLedGeo} material={resources.frontLedMat} position={[0, -0.01, 1.1]} />
        {[-1.1, 1.1].map(x => (
          <mesh key={x} geometry={resources.heatsinkRibGeo} material={resources.silverMat} position={[x, 0.0, 0]} />
        ))}
        <mesh geometry={resources.ceramicDeckGeo} material={resources.frostDeckMat} position={[0, 0.08, 0]} />
        <mesh geometry={resources.pcbGeo} material={resources.pcbMat} position={[0, 0.122, 0]} />
        <mesh geometry={resources.lightChannelGeo} material={resources.channelGlowMat} position={[0, 0.135, 0]} />
        <mesh ref={emblemRef} geometry={resources.shieldGeo} material={resources.emblemGlowMat} position={[0, 0.57, 0]} />
        {[
          [-0.72, 0.32, -0.72],
          [0.72, 0.32, -0.72],
          [-0.72, 0.32, 0.72],
          [0.72, 0.32, 0.72],
        ].map((pos, i) => (
          <mesh key={i} geometry={resources.standoffGeo} material={resources.silverMat} position={pos} />
        ))}
        <mesh ref={coreGlassRef} geometry={resources.glassPlateGeo} material={resources.glassMat} position={[0, 0.53, 0]} />
      </group>

      {/* Curved GLSL flowing-energy pathways & signal packets */}
      {resources.tubeGeos.map((tubeGeo, idx) => (
        <group key={MODULE_SPECS[idx].id}>
          <mesh ref={el => { pathMeshRefs.current[idx] = el; }} geometry={tubeGeo} material={resources.pathShaders[idx]} />
          <mesh ref={el => { pulseRefs.current[idx] = el; }} geometry={resources.pulseGeo}>
            <meshStandardMaterial color={MODULE_SPECS[idx].pulse} emissive={MODULE_SPECS[idx].pulse} emissiveIntensity={0.65} />
          </mesh>
        </group>
      ))}

      {/* 6 Distinct Connected Ecosystem Modules */}
      {MODULE_SPECS.map((mod, idx) => (
        <group key={mod.id} position={mod.pos} onClick={event => { event.stopPropagation(); onInspect(mod.id); }}>
          {selected === mod.id && <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.06, 0]}><ringGeometry args={[0.56, 0.59, 48]} /><meshBasicMaterial color="#4F46E5" /></mesh>}
          <mesh geometry={resources.modBaseGeo} material={resources.moduleChassisMat} />

          {mod.id === 'studio' && (
            <group position={[0, 0.14, 0]}>
              {[-0.19, 0, 0.19].map((x, nIdx) => (
                <mesh key={nIdx} geometry={resources.nodeSphereGeo} material={nIdx === 1 ? resources.indigoAccentMat : resources.whiteCeramicMat} position={[x, 0.02, nIdx === 1 ? -0.05 : 0.05]} />
              ))}
            </group>
          )}

          {mod.id === 'runtime' && (
            <group>
              <mesh geometry={resources.modBladeGeo} material={resources.whiteCeramicMat} position={[0, 0.1, 0]} />
              <mesh geometry={resources.modBladeGeo} material={resources.silverMat} position={[0, 0.18, 0]} />
            </group>
          )}

          {mod.id === 'evidence' && (
            <group>
              <mesh geometry={resources.modBladeGeo} material={resources.glassMat} position={[0, 0.1, 0]} />
              <mesh geometry={resources.modBladeGeo} material={resources.whiteCeramicMat} position={[0, 0.18, 0]} />
            </group>
          )}

          {mod.id === 'evaluation' && (
            <mesh geometry={resources.modBladeGeo} material={resources.indigoAccentMat} position={[0, 0.1, 0]} />
          )}

          {mod.id === 'governance' && (
            <group position={[0, 0.18, 0]}>
              <mesh geometry={resources.archPillarGeo} material={resources.silverMat} position={[-0.2, 0, 0]} />
              <mesh geometry={resources.archPillarGeo} material={resources.silverMat} position={[0.2, 0, 0]} />
              <mesh geometry={resources.archBeamGeo} material={resources.whiteCeramicMat} position={[0, 0.16, 0]} />
            </group>
          )}

          {mod.id === 'novabank' && (
            <mesh geometry={resources.screenGeo} material={resources.whiteCeramicMat} position={[0, 0.22, 0]} rotation={[-0.28, 0, 0]} />
          )}

          <mesh position={[0, 0.075, 0.23]}>
            <boxGeometry args={[0.48, 0.026, 0.036]} />
            <meshStandardMaterial
              ref={el => { beaconMatRefs.current[idx] = el; }}
              color={mod.pulse}
              emissive={mod.pulse}
              emissiveIntensity={0.35}
            />
          </mesh>
        </group>
      ))}
    </group>
  );
}

export default function EcosystemScene({ pointerRef, paused, onReady, selected, onInspect, markers }) {
  return (
    <SceneCanvas camera={{ position: [0, 4.45, 5.8], fov: 34 }} lighting="light-studio" paused={paused} onReady={onReady}>
      <IntelligenceCoreAssembly pointerRef={pointerRef} paused={paused} selected={selected} onInspect={onInspect} markers={markers} />
    </SceneCanvas>
  );
}
