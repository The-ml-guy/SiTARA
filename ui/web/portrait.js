// Optional WebGL portrait. Load only when selected in Appearance.
function startPortrait() {

    const state = {
      morphCurrent: 0.02,
      morphTarget: 0.78,
      aiMode: 'SOLID',
      overdrive: 0.0,
      overdriveTarget: 0.0,

      mouseNDC: new THREE.Vector2(0, 0),
      smoothMouse: new THREE.Vector2(0, 0),

      shockwaveOrigin: new THREE.Vector3(0, 0, 1.2),
      shockwaveTime: 10.0,

      audioLevel: 0.0,
      isSpeaking: false,
      speechPhase: 0.0,
      wakeWordActive: false,
      ttsEnabled: true,

      blinkValue: 0.0,
      nextBlinkTime: 2.5,

      palette: 'cyber',
      palettes: {
        cyber: {
          liquidA: new THREE.Color(0x00f0ff), liquidB: new THREE.Color(0x0044ff),
          solidA: new THREE.Color(0x70f8ff), solidB: new THREE.Color(0xff9d00),
          eyeGlow: new THREE.Color(0x00ffff), accentHex: '#00f0ff'
        },
        mercury: {
          liquidA: new THREE.Color(0xe2e8f0), liquidB: new THREE.Color(0x475569),
          solidA: new THREE.Color(0xffffff), solidB: new THREE.Color(0x94a3b8),
          eyeGlow: new THREE.Color(0x38bdf8), accentHex: '#e2e8f0'
        },
        solar: {
          liquidA: new THREE.Color(0xffaa00), liquidB: new THREE.Color(0x9a3412),
          solidA: new THREE.Color(0xfef08a), solidB: new THREE.Color(0xf97316),
          eyeGlow: new THREE.Color(0xffffff), accentHex: '#fbbf24'
        },
        obsidian: {
          liquidA: new THREE.Color(0xa855f7), liquidB: new THREE.Color(0x1e1b4b),
          solidA: new THREE.Color(0xe879f9), solidB: new THREE.Color(0x38bdf8),
          eyeGlow: new THREE.Color(0xf0abfc), accentHex: '#c084fc'
        }
      }
    };

    // =========================================================================
    // 2. PROCEDURAL 3D HUMAN FACE TOPOLOGY
    // =========================================================================
    function evaluateHumanFaceSurface(x, y) {
      const headWidth = 1.02 - 0.16 * Math.max(0, -y);
      const nx = x / headWidth;
      const ny = y / 1.38;
      const radial2 = nx * nx + ny * ny;

      const dome = Math.sqrt(Math.max(0.0, 1.0 - Math.min(1.0, radial2 * 0.96)));
      let z = dome * 0.92;

      if (y < -0.15) {
        const jawT = Math.min(1.0, (-y - 0.15) / 1.15);
        const chinFocus = Math.exp(-Math.pow(x / (0.48 - 0.22 * jawT), 2.0));
        z += chinFocus * 0.16 * Math.sin(jawT * Math.PI);
        const chinTip = Math.exp(-((x * x) / 0.045 + Math.pow(y + 1.14, 2) / 0.025));
        z += chinTip * 0.13;
        const cheekHollow = Math.exp(-((Math.pow(Math.abs(x) - 0.56, 2)) / 0.05 + Math.pow(y + 0.45, 2) / 0.09));
        z -= cheekHollow * 0.11;
      }

      const forehead = Math.exp(-((x * x) / 0.45 + Math.pow(y - 0.68, 2) / 0.18));
      z += forehead * 0.11;

      const browRidge = Math.exp(-((Math.pow(Math.abs(x) - 0.28, 2)) / 0.08 + Math.pow(y - 0.26, 2) / 0.014));
      const glabella = Math.exp(-((x * x) / 0.03 + Math.pow(y - 0.24, 2) / 0.015));
      z += browRidge * 0.13 + glabella * 0.09;

      const eyeX = 0.31, eyeY = 0.11;
      const dxEye = Math.abs(x) - eyeX, dyEye = y - eyeY;
      const socketDist2 = (dxEye * dxEye) / 0.036 + (dyEye * dyEye) / 0.013;
      z -= Math.exp(-socketDist2 * 1.45) * 0.21;

      const eyeballDist2 = (dxEye * dxEye) / 0.014 + (dyEye * dyEye) / 0.008;
      let featureType = 0.0;
      if (eyeballDist2 < 1.0) {
        z += Math.sqrt(Math.max(0, 1.0 - eyeballDist2)) * 0.13;
        featureType = 1.0;
      }

      const cheekBone = Math.exp(-((Math.pow(Math.abs(x) - 0.48, 2)) / 0.055 + Math.pow(y + 0.08, 2) / 0.045));
      z += cheekBone * 0.14;

      if (y > -0.45 && y < 0.26) {
        const noseT = (0.24 - y) / 0.62;
        const noseProfile = Math.sin(Math.max(0, Math.min(1, noseT)) * Math.PI * 0.82);
        const noseWidth = 0.065 + 0.065 * Math.pow(Math.max(0, noseT), 1.4);
        z += Math.exp(-(x * x) / (noseWidth * noseWidth)) * noseProfile * 0.31;
        z += Math.exp(-((x * x) / 0.009 + Math.pow(y + 0.28, 2) / 0.006)) * 0.11;
        z += Math.exp(-((Math.pow(Math.abs(x) - 0.125, 2)) / 0.0045 + Math.pow(y + 0.31, 2) / 0.004)) * 0.075;
        z -= Math.exp(-((Math.pow(Math.abs(x) - 0.075, 2)) / 0.0018 + Math.pow(y + 0.34, 2) / 0.0014)) * 0.065;
      }

      z -= Math.exp(-((x * x) / 0.003 + Math.pow(y + 0.43, 2) / 0.006)) * 0.035;

      const mouthWidth = 0.24, mouthY = -0.56, mx = x / mouthWidth;
      if (Math.abs(mx) < 1.25 && Math.abs(y - mouthY) < 0.22) {
        const arch = Math.cos(Math.min(1.0, Math.abs(mx)) * Math.PI * 0.5);
        const cupidsBow = 1.0 - 0.22 * Math.exp(-(x * x) / 0.0025);
        const upperLip = Math.exp(-Math.pow((y - (mouthY + 0.036 * arch * cupidsBow)) / 0.024, 2)) * Math.pow(arch, 0.75);
        const lowerLip = Math.exp(-Math.pow((y - (mouthY - 0.044 * arch)) / 0.030, 2)) * Math.pow(arch, 0.75);
        const lipParting = Math.exp(-Math.pow((y - (mouthY - 0.004 * arch)) / 0.008, 2)) * arch;
        z += (upperLip * 0.115 + lowerLip * 0.125 - lipParting * 0.075);
        if (upperLip + lowerLip > 0.32) featureType = 2.0;
      }

      const circuitWave1 = Math.sin(x * 16.0 + Math.sin(y * 9.0) * 1.5);
      const circuitWave2 = Math.cos(y * 18.0 - Math.abs(x) * 10.0);
      if ((Math.abs(circuitWave1) > 0.965 || Math.abs(circuitWave2) > 0.975) && (Math.abs(x) > 0.36 || y > 0.48) && featureType === 0.0) {
        featureType = 3.0;
        z += 0.012;
      }

      return { z, featureType, radial2 };
    }

    // =========================================================================
    // 3. THREE.JS SCENE, PARTICLE FACE, INNER SHELL & HALOS
    // =========================================================================
    const container = document.getElementById('canvas-container');
    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x03060c, 0.085);

    const camera = new THREE.PerspectiveCamera(42, container.clientWidth / container.clientHeight, 0.1, 100);
    camera.position.set(0, 0.04, 4.35);

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance', alpha: true });
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(renderer.domElement);

    const headGroup = new THREE.Group();
    scene.add(headGroup);

    const PARTICLE_COUNT = 28800;
    const particleGeo = new THREE.BufferGeometry();
    const solidPositions = new Float32Array(PARTICLE_COUNT * 3);
    const liquidPositions = new Float32Array(PARTICLE_COUNT * 3);
    const normals = new Float32Array(PARTICLE_COUNT * 3);
    const randomSeeds = new Float32Array(PARTICLE_COUNT * 4);

    let pIdx = 0, attempts = 0;
    while (pIdx < PARTICLE_COUNT && attempts < PARTICLE_COUNT * 8) {
      attempts++;
      let x = (Math.random() * 2 - 1) * 1.05;
      let y = (Math.random() * 2 - 1) * 1.40;
      if (pIdx < PARTICLE_COUNT * 0.35) {
        x = (Math.random() * 2 - 1) * 0.62;
        y = -0.75 + Math.random() * 1.15;
      }
      const surf = evaluateHumanFaceSurface(x, y);
      if (surf.radial2 > 0.98) continue;

      const eps = 0.015;
      const sx = evaluateHumanFaceSurface(x + eps, y).z;
      const sy = evaluateHumanFaceSurface(x, y + eps).z;
      const nx = surf.z - sx, ny = surf.z - sy, nz = eps;
      const nLen = Math.hypot(nx, ny, nz) || 1.0;

      solidPositions[pIdx * 3 + 0] = x;
      solidPositions[pIdx * 3 + 1] = y;
      solidPositions[pIdx * 3 + 2] = surf.z;
      normals[pIdx * 3 + 0] = nx / nLen;
      normals[pIdx * 3 + 1] = ny / nLen;
      normals[pIdx * 3 + 2] = nz / nLen;

      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      const rLiquid = 1.15 + Math.sin(theta * 3.0 + phi * 4.0) * 0.25 + (Math.random() - 0.5) * 0.35;
      liquidPositions[pIdx * 3 + 0] = rLiquid * Math.sin(phi) * Math.cos(theta);
      liquidPositions[pIdx * 3 + 1] = rLiquid * Math.cos(phi) * 1.08;
      liquidPositions[pIdx * 3 + 2] = rLiquid * Math.sin(phi) * Math.sin(theta) * 0.85;

      randomSeeds[pIdx * 4 + 0] = Math.random();
      randomSeeds[pIdx * 4 + 1] = Math.random() * Math.PI * 2;
      randomSeeds[pIdx * 4 + 2] = 0.65 + Math.random() * 0.95;
      randomSeeds[pIdx * 4 + 3] = surf.featureType;
      pIdx++;
    }

    particleGeo.setAttribute('position', new THREE.BufferAttribute(solidPositions, 3));
    particleGeo.setAttribute('aLiquidPos', new THREE.BufferAttribute(liquidPositions, 3));
    particleGeo.setAttribute('aNormal', new THREE.BufferAttribute(normals, 3));
    particleGeo.setAttribute('aSeed', new THREE.BufferAttribute(randomSeeds, 4));

    const particleVertexShader = `
      uniform float uTime; uniform float uMorph; uniform float uAudioLevel;
      uniform float uSpeechPhase; uniform float uBlink; uniform float uOverdrive;
      uniform vec3 uShockOrigin; uniform float uShockTime; uniform float uPixelRatio;
      attribute vec3 aLiquidPos; attribute vec3 aNormal; attribute vec4 aSeed;
      varying float vMorph; varying float vFeature; varying float vEnergy;
      varying float vFresnel; varying vec3 vNormalView; varying vec2 vFaceUV;

      vec4 permute(vec4 x){return mod(((x*34.0)+1.0)*x, 289.0);}
      vec4 taylorInvSqrt(vec4 r){return 1.79284291400159 - 0.85373472095314 * r;}
      float snoise(vec3 v){
        const vec2 C = vec2(1.0/6.0, 1.0/3.0); const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
        vec3 i = floor(v + dot(v, C.yyy)); vec3 x0 = v - i + dot(i, C.xxx);
        vec3 g = step(x0.yzx, x0.xyz); vec3 l = 1.0 - g;
        vec3 i1 = min(g.xyz, l.zxy); vec3 i2 = max(g.xyz, l.zxy);
        vec3 x1 = x0 - i1 + C.xxx; vec3 x2 = x0 - i2 + 2.0*C.xxx; vec3 x3 = x0 - 1.0 + 3.0*C.xxx;
        i = mod(i, 289.0);
        vec4 p = permute(permute(permute(i.z + vec4(0.0,i1.z,i2.z,1.0)) + i.y + vec4(0.0,i1.y,i2.y,1.0)) + i.x + vec4(0.0,i1.x,i2.x,1.0));
        float n_ = 1.0/7.0; vec3 ns = n_ * D.wyz - D.xzx;
        vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
        vec4 x_ = floor(j * ns.z); vec4 y_ = floor(j - 7.0 * x_);
        vec4 x = x_ * ns.x + ns.yyyy; vec4 y = y_ * ns.x + ns.yyyy;
        vec4 h = 1.0 - abs(x) - abs(y);
        vec4 b0 = vec4(x.xy, y.xy); vec4 b1 = vec4(x.zw, y.zw);
        vec4 s0 = floor(b0)*2.0 + 1.0; vec4 s1 = floor(b1)*2.0 + 1.0;
        vec4 sh = -step(h, vec4(0.0));
        vec4 a0 = b0.xzyw + s0.xzyw*sh.xxyy; vec4 a1 = b1.xzyw + s1.xzyw*sh.zzww;
        vec3 p0 = vec3(a0.xy,h.x); vec3 p1 = vec3(a0.zw,h.y); vec3 p2 = vec3(a1.xy,h.z); vec3 p3 = vec3(a1.zw,h.w);
        vec4 norm = taylorInvSqrt(vec4(dot(p0,p0), dot(p1,p1), dot(p2,p2), dot(p3,p3)));
        p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
        vec4 m = max(0.6 - vec4(dot(x0,x0), dot(x1,x1), dot(x2,x2), dot(x3,x3)), 0.0);
        m = m * m;
        return 42.0 * dot(m*m, vec4(dot(p0,x0), dot(p1,x1), dot(p2,x2), dot(p3,x3)));
      }
      vec3 fluidFlow(vec3 p, float t) {
        return vec3(
          snoise(p * 1.45 + vec3(0.0, t * 0.55, t * 0.3)),
          snoise(p * 1.45 + vec3(t * 0.4, 3.1, -t * 0.45)),
          snoise(p * 1.45 + vec3(-t * 0.35, -t * 0.5, 7.2))
        );
      }
      void main() {
        float seed = aSeed.x, phase = aSeed.y, sizeScale = aSeed.z, feature = aSeed.w;
        vFeature = feature; vFaceUV = position.xy;
        float staggeredMorph = smoothstep(clamp(seed*0.32 - 0.12, 0.0, 0.35), clamp(0.68 + seed*0.32, 0.65, 1.0), uMorph);
        vMorph = staggeredMorph;

        vec3 solidPos = position;
        if (solidPos.y < -0.46) {
          float jawFactor = smoothstep(-0.46, -1.15, solidPos.y);
          float mouthOpen = uAudioLevel * 0.14 * (0.6 + 0.4 * sin(uSpeechPhase));
          solidPos.y -= jawFactor * mouthOpen;
          solidPos.z -= jawFactor * mouthOpen * 0.35;
          if (feature > 1.5 && feature < 2.5) solidPos.z += uAudioLevel * 0.04;
        }
        if (feature > 0.5 && feature < 1.5 && uBlink > 0.01) {
          solidPos.y = mix(solidPos.y, 0.11, uBlink * 0.85);
          solidPos.z += uBlink * 0.02;
        }

        vec3 flow = fluidFlow(aLiquidPos * 0.9, uTime);
        float liquidWave = sin(aLiquidPos.y * 5.0 - uTime * 3.2 + phase) * 0.08;
        vec3 liquidPos = aLiquidPos + flow * (0.48 + uAudioLevel * 0.35) + normalize(aLiquidPos + 0.001) * liquidWave;

        float midArc = sin(staggeredMorph * 3.14159265);
        float swirlAngle = midArc * (1.6 + seed * 1.4) * sin(uTime * 0.8 + phase);
        float ca = cos(swirlAngle), sa = sin(swirlAngle);
        vec3 blendedPos = mix(liquidPos, solidPos, staggeredMorph);
        vec2 rotatedXZ = mat2(ca, -sa, sa, ca) * blendedPos.xz;
        blendedPos.xz = mix(blendedPos.xz, rotatedXZ, midArc * 0.65);
        blendedPos += flow * midArc * 0.24;

        if (uOverdrive > 0.01) {
          blendedPos += aNormal * sin(uTime * 28.0 + phase * 6.0) * 0.035 * uOverdrive;
        }

        float shockEnergy = 0.0;
        if (uShockTime < 2.8) {
          float distToShock = distance(blendedPos, uShockOrigin);
          float waveRadius = uShockTime * 1.85;
          float waveBand = exp(-pow((distToShock - waveRadius) * 4.5, 2.0)) * exp(-uShockTime * 1.25);
          blendedPos += aNormal * waveBand * 0.26;
          shockEnergy = waveBand;
        }
        blendedPos += aNormal * (uAudioLevel * 0.045 * (0.3 + 0.7 * seed));

        vec4 mvPosition = modelViewMatrix * vec4(blendedPos, 1.0);
        gl_Position = projectionMatrix * mvPosition;

        vec3 transformedNormal = normalize(normalMatrix * mix(normalize(liquidPos), aNormal, staggeredMorph));
        vNormalView = transformedNormal;
        vFresnel = pow(1.0 - max(dot(normalize(-mvPosition.xyz), transformedNormal), 0.0), 2.5);
        vEnergy = clamp(midArc * 0.8 + shockEnergy * 1.5 + uAudioLevel * 0.7 + uOverdrive * 0.6, 0.0, 1.5);

        float baseSize = mix(4.2, 2.35, staggeredMorph) * sizeScale;
        if (feature > 0.5 && feature < 1.5) baseSize *= 1.35;
        if (feature > 2.5) baseSize *= 1.25;
        baseSize += shockEnergy * 3.5 + uAudioLevel * 1.4;
        gl_PointSize = baseSize * uPixelRatio * (3.2 / max(0.8, -mvPosition.z));
      }
    `;

    const particleFragmentShader = `
      uniform float uTime; uniform float uOverdrive;
      uniform vec3 uLiquidColorA; uniform vec3 uLiquidColorB;
      uniform vec3 uSolidColorA; uniform vec3 uSolidColorB; uniform vec3 uEyeColor;
      varying float vMorph; varying float vFeature; varying float vEnergy;
      varying float vFresnel; varying vec3 vNormalView; varying vec2 vFaceUV;

      void main() {
        vec2 uv = gl_PointCoord * 2.0 - 1.0;
        float r2 = dot(uv, uv);
        if (r2 > 1.0) discard;

        float radialFalloff = pow(1.0 - r2, mix(1.35, 2.1, vMorph));
        vec2 specOffset = uv - vec2(-0.32, -0.32);
        float specularDot = exp(-dot(specOffset, specOffset) * 11.0) * (1.0 - vMorph * 0.55);

        float gradMix = clamp(vNormalView.y * 0.5 + 0.5 + vFresnel * 0.4, 0.0, 1.0);
        vec3 baseCol = mix(
          mix(uLiquidColorB, uLiquidColorA, gradMix),
          mix(uSolidColorA, uSolidColorB, vFresnel * 0.85 + sin(vFaceUV.y * 6.0 + uTime) * 0.15),
          vMorph
        );

        if (vMorph > 0.35) {
          if (vFeature > 0.5 && vFeature < 1.5) {
            float eyeDist = length(vec2(abs(vFaceUV.x) - 0.31, vFaceUV.y - 0.11));
            baseCol = mix(baseCol, uEyeColor * 1.85, smoothstep(0.11, 0.05, eyeDist) * vMorph);
          }
          if (vFeature > 2.5) {
            float pulse = 0.65 + 0.35 * sin(uTime * 4.5 - vFaceUV.y * 12.0);
            baseCol = mix(baseCol, uSolidColorB * 1.5, 0.6 * vMorph * pulse);
          }
        }
        if (uOverdrive > 0.01) {
          vec3 chroma = vec3(
            0.5 + 0.5 * sin(uTime * 8.0 + vFaceUV.x * 5.0),
            0.5 + 0.5 * sin(uTime * 8.0 + vFaceUV.y * 5.0 + 2.09),
            0.5 + 0.5 * sin(uTime * 8.0 + (vFaceUV.x + vFaceUV.y) * 5.0 + 4.18)
          );
          baseCol = mix(baseCol, chroma * 1.4, uOverdrive * 0.55);
        }
        vec3 finalColor = baseCol + vec3(1.0) * (specularDot * 0.85 + vEnergy * 0.32);
        gl_FragColor = vec4(finalColor, radialFalloff * mix(0.78, 0.94, vMorph));
      }
    `;

    const particleUniforms = {
      uTime: { value: 0 }, uMorph: { value: state.morphCurrent }, uAudioLevel: { value: 0 },
      uSpeechPhase: { value: 0 }, uBlink: { value: 0 }, uOverdrive: { value: 0 },
      uShockOrigin: { value: new THREE.Vector3(0, 0, 1.2) }, uShockTime: { value: 10.0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio, 2) },
      uLiquidColorA: { value: state.palettes.cyber.liquidA.clone() },
      uLiquidColorB: { value: state.palettes.cyber.liquidB.clone() },
      uSolidColorA: { value: state.palettes.cyber.solidA.clone() },
      uSolidColorB: { value: state.palettes.cyber.solidB.clone() },
      uEyeColor: { value: state.palettes.cyber.eyeGlow.clone() }
    };

    const faceParticles = new THREE.Points(particleGeo, new THREE.ShaderMaterial({
      uniforms: particleUniforms, vertexShader: particleVertexShader, fragmentShader: particleFragmentShader,
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
    }));
    headGroup.add(faceParticles);

    const shellGeo = new THREE.PlaneGeometry(2.15, 2.85, 96, 128);
    const shellPosAttr = shellGeo.attributes.position;
    const shellFeature = new Float32Array(shellPosAttr.count);
    for (let i = 0; i < shellPosAttr.count; i++) {
      const vx = shellPosAttr.getX(i), vy = shellPosAttr.getY(i);
      const surf = evaluateHumanFaceSurface(vx, vy);
      const edgeFade = Math.max(0.0, 1.0 - Math.pow(Math.min(1.0, surf.radial2), 2.2));
      shellPosAttr.setZ(i, (surf.z - 0.035) * edgeFade - (1.0 - edgeFade) * 0.45);
      shellFeature[i] = surf.radial2;
    }
    shellGeo.computeVertexNormals();
    shellGeo.setAttribute('aRadial', new THREE.BufferAttribute(shellFeature, 1));

    const innerShellMesh = new THREE.Mesh(shellGeo, new THREE.ShaderMaterial({
      uniforms: {
        uTime: particleUniforms.uTime, uMorph: particleUniforms.uMorph, uAudioLevel: particleUniforms.uAudioLevel,
        uLiquidColorA: particleUniforms.uLiquidColorA, uLiquidColorB: particleUniforms.uLiquidColorB,
        uSolidColorA: particleUniforms.uSolidColorA, uSolidColorB: particleUniforms.uSolidColorB
      },
      vertexShader: `
        uniform float uTime; uniform float uMorph; uniform float uAudioLevel;
        attribute float aRadial; varying vec3 vNormal; varying vec3 vViewPos; varying float vRadial; varying vec2 vPosXY;
        void main() {
          vRadial = aRadial; vPosXY = position.xy; vec3 pos = position;
          float liquidRipple = (1.0 - uMorph) * 0.14 * (sin(pos.x*5.0 + uTime*2.6) * cos(pos.y*4.5 - uTime*2.1) + 0.5 * sin(length(pos.xy)*8.0 - uTime*3.8));
          pos.z += liquidRipple + uAudioLevel * 0.035 * (1.0 - aRadial);
          vec4 mvPos = modelViewMatrix * vec4(pos, 1.0);
          vViewPos = -mvPos.xyz; vNormal = normalize(normalMatrix * normal);
          gl_Position = projectionMatrix * mvPos;
        }
      `,
      fragmentShader: `
        uniform float uTime; uniform float uMorph;
        uniform vec3 uLiquidColorA; uniform vec3 uLiquidColorB; uniform vec3 uSolidColorA; uniform vec3 uSolidColorB;
        varying vec3 vNormal; varying vec3 vViewPos; varying float vRadial; varying vec2 vPosXY;
        void main() {
          if (vRadial > 0.94) discard;
          float edgeAlpha = smoothstep(0.94, 0.55, vRadial);
          float fresnel = pow(1.0 - max(dot(normalize(vNormal), normalize(vViewPos)), 0.0), 2.8);
          float chromeBand = 0.5 + 0.5 * sin(vNormal.x * 9.0 + vNormal.y * 7.0 + uTime * 1.5);
          vec3 liqCore = mix(uLiquidColorB * 0.35, uLiquidColorA * 0.85, chromeBand * fresnel);
          float contour = smoothstep(0.92, 0.99, abs(sin(vPosXY.y * 42.0 - uTime * 1.8)));
          vec3 solCore = mix(uSolidColorA * 0.12, uSolidColorB * 0.65, fresnel + contour * 0.35);
          gl_FragColor = vec4(mix(liqCore, solCore, uMorph), edgeAlpha * mix(0.42, 0.28, uMorph) * (0.35 + fresnel * 0.95));
        }
      `,
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
    }));
    headGroup.add(innerShellMesh);

    const ringGroup = new THREE.Group();
    scene.add(ringGroup);
    const createHaloRing = (radius, opacity, dashCount) => {
      const pts = [];
      for (let i = 0; i <= 160; i++) {
        const a = (i / 160) * Math.PI * 2;
        pts.push(new THREE.Vector3(Math.cos(a) * radius, Math.sin(a) * radius, 0));
      }
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const line = new THREE.Line(geo, new THREE.LineDashedMaterial({
        color: 0x00f0ff, transparent: true, opacity,
        dashSize: (Math.PI * 2 * radius) / (dashCount * 2), gapSize: (Math.PI * 2 * radius) / (dashCount * 2)
      }));
      line.computeLineDistances();
      return line;
    };
    const haloOuter = createHaloRing(1.88, 0.16, 24);
    const haloInner = createHaloRing(1.56, 0.12, 48);
    haloOuter.position.z = -0.55; haloInner.position.z = -0.35;
    ringGroup.add(haloOuter, haloInner);

    const dustGeo = new THREE.BufferGeometry();
    const dustPos = new Float32Array(900 * 3);
    for (let i = 0; i < 900; i++) {
      dustPos[i * 3 + 0] = (Math.random() - 0.5) * 11;
      dustPos[i * 3 + 1] = (Math.random() - 0.5) * 8;
      dustPos[i * 3 + 2] = -1.5 - Math.random() * 5;
    }
    dustGeo.setAttribute('position', new THREE.BufferAttribute(dustPos, 3));
    const ambientDust = new THREE.Points(dustGeo, new THREE.PointsMaterial({ color: 0x38bdf8, size: 0.025, transparent: true, opacity: 0.35 }));
    scene.add(ambientDust);

    // =========================================================================
    // 4. HUD CONTROLS, SHOCKWAVES & PALETTE
    // =========================================================================
    const morphSlider = document.getElementById('morph-slider');
    const morphPercentDisplay = document.getElementById('morph-percent-display');
    const telemetryCohesion = document.getElementById('telemetry-cohesion');
    const aiPhaseBadge = document.getElementById('ai-phase-badge');
    const statePills = document.querySelectorAll('.state-pill');
    const paletteBtns = document.querySelectorAll('.palette-btn');

    function setAIState(mode, customTarget = null) {
      state.aiMode = mode;
      statePills.forEach(btn => {
        const isMatch = btn.dataset.state === mode;
        btn.setAttribute('aria-pressed', String(isMatch));
        btn.classList.toggle('active', isMatch);
        btn.classList.toggle('border-cyan-400/50', isMatch);
        btn.classList.toggle('bg-cyan-500/20', isMatch);
        btn.classList.toggle('text-cyan-200', isMatch);
        btn.classList.toggle('border-white/10', !isMatch);
        btn.classList.toggle('bg-white/5', !isMatch);
        btn.classList.toggle('text-slate-300', !isMatch);
      });
      aiPhaseBadge.textContent = mode;
      if (mode === 'LIQUID') { state.morphTarget = customTarget ?? 0.04; state.overdriveTarget = 0.0; }
      else if (mode === 'SYNTHESIZING') { state.morphTarget = customTarget ?? 0.48; state.overdriveTarget = 0.0; }
      else if (mode === 'SOLID') { state.morphTarget = customTarget ?? 0.96; state.overdriveTarget = 0.0; }
      else if (mode === 'OVERDRIVE') { state.morphTarget = customTarget ?? 0.85; state.overdriveTarget = 1.0; }
    }

    morphSlider.addEventListener('input', (e) => {

      const val = parseFloat(e.target.value) / 100;
      if (val < 0.25) setAIState('LIQUID', val);
      else if (val < 0.72) setAIState('SYNTHESIZING', val);
      else setAIState('SOLID', val);
    });

    statePills.forEach(btn => {
      btn.addEventListener('click', () => {

        setAIState(btn.dataset.state);
        triggerShockwave(new THREE.Vector3(0, 0, 1.1));
        showToast(`PHASE SHIFT // ${btn.dataset.state}`);
      });
    });

    let targetPalette = state.palettes.cyber;
    paletteBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.palette;
        state.palette = key;
        paletteBtns.forEach(b => b.setAttribute('aria-pressed', String(btn === b)));
        targetPalette = state.palettes[key];
        document.documentElement.style.setProperty('--accent', targetPalette.accentHex);
        paletteBtns.forEach(b => {
          b.classList.remove('border-2', 'border-white', 'scale-110');
          b.classList.add('border', 'border-white/30', 'opacity-80');
        });
        btn.classList.add('border-2', 'border-white', 'scale-110');
        btn.classList.remove('border', 'border-white/30', 'opacity-80');
        showToast(`SPECTRUM // ${key.toUpperCase()}`);
      });
    });

    const raycaster = new THREE.Raycaster();
    const hitPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), -0.7);
    function triggerShockwave(worldPoint) {
      particleUniforms.uShockOrigin.value.copy(headGroup.worldToLocal(worldPoint.clone()));
      particleUniforms.uShockTime.value = 0.0;
      state.shockwaveTime = 0.0;
    }
    window.addEventListener('pointermove', (e) => {
      if (!container.clientWidth) return;
      state.mouseNDC.x = ((e.clientX - container.getBoundingClientRect().left) / container.clientWidth) * 2 - 1;
      state.mouseNDC.y = -((e.clientY - container.getBoundingClientRect().top) / container.clientHeight) * 2 + 1;
    });
    renderer.domElement.addEventListener('pointerdown', (e) => {

      state.mouseNDC.x = ((e.clientX - container.getBoundingClientRect().left) / container.clientWidth) * 2 - 1;
      state.mouseNDC.y = -((e.clientY - container.getBoundingClientRect().top) / container.clientHeight) * 2 + 1;
      raycaster.setFromCamera(state.mouseNDC, camera);
      const pt = new THREE.Vector3();
      if (raycaster.ray.intersectPlane(hitPlane, pt)) {
        pt.x = Math.max(-1.1, Math.min(1.1, pt.x));
        pt.y = Math.max(-1.3, Math.min(1.3, pt.y));
        triggerShockwave(pt);
      }
    });

    // =========================================================================

    window.addEventListener('resize', () => {
      if (!container.clientWidth) return;
      camera.aspect = container.clientWidth / container.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(container.clientWidth, container.clientHeight);
      const pr = Math.min(window.devicePixelRatio, 2);
      renderer.setPixelRatio(pr);
      particleUniforms.uPixelRatio.value = pr;
    });

    const clock = new THREE.Clock();
    let frameCount = 0, lastFpsTime = performance.now();
    const fpsEl = document.getElementById('telemetry-fps');

    function animate() {
      if (document.body.dataset.visual !== 'face') return;
      requestAnimationFrame(animate);
      state.isSpeaking = document.body.classList.contains('busy');
      if (!container.clientWidth) return;
      const dt = Math.min(clock.getDelta(), 0.05);
      const elapsed = clock.getElapsedTime();

      frameCount++;
      const now = performance.now();
      if (now - lastFpsTime >= 500) {
        fpsEl.textContent = `${Math.round((frameCount * 1000) / (now - lastFpsTime))} FPS`;
        frameCount = 0; lastFpsTime = now;
      }

      state.morphCurrent += (state.morphTarget - state.morphCurrent) * Math.min(1.0, dt * 3.4);
      state.overdrive += (state.overdriveTarget - state.overdrive) * Math.min(1.0, dt * 4.0);

      const pct = Math.round(state.morphCurrent * 100);
      if (document.activeElement !== morphSlider) morphSlider.value = pct;
      morphPercentDisplay.textContent = pct < 20 ? `${100 - pct}% LIQUID` : `${pct}% SOLID`;
      telemetryCohesion.textContent = `${(state.morphCurrent * 100).toFixed(1)}%`;

      const lerpSpeed = Math.min(1.0, dt * 4.5);
      particleUniforms.uLiquidColorA.value.lerp(targetPalette.liquidA, lerpSpeed);
      particleUniforms.uLiquidColorB.value.lerp(targetPalette.liquidB, lerpSpeed);
      particleUniforms.uSolidColorA.value.lerp(targetPalette.solidA, lerpSpeed);
      particleUniforms.uSolidColorB.value.lerp(targetPalette.solidB, lerpSpeed);
      particleUniforms.uEyeColor.value.lerp(targetPalette.eyeGlow, lerpSpeed);
      haloOuter.material.color.lerp(targetPalette.liquidA, lerpSpeed);
      haloInner.material.color.lerp(targetPalette.solidB, lerpSpeed);

      let targetAudio = state.isSpeaking
        ? (state.speechPhase += dt * 16.0, 0.35 + 0.45 * Math.abs(Math.sin(state.speechPhase) * Math.cos(state.speechPhase * 0.43)))
        : 0.04 + 0.03 * Math.sin(elapsed * 2.2);
      state.audioLevel += (targetAudio - state.audioLevel) * Math.min(1.0, dt * 14.0);



      if (elapsed > state.nextBlinkTime) {
        const b = elapsed - state.nextBlinkTime;
        if (b < 0.22) state.blinkValue = Math.sin((b / 0.22) * Math.PI);
        else { state.blinkValue = 0.0; state.nextBlinkTime = elapsed + 2.6 + Math.random() * 3.8; }
      }

      state.smoothMouse.lerp(state.mouseNDC, Math.min(1.0, dt * 5.0));
      const trackWeight = 0.25 + 0.75 * state.morphCurrent;
      headGroup.rotation.y += (state.smoothMouse.x * 0.42 * trackWeight + Math.sin(elapsed * 0.55) * 0.06 - headGroup.rotation.y) * Math.min(1.0, dt * 6.0);
      headGroup.rotation.x += (-state.smoothMouse.y * 0.28 * trackWeight + Math.cos(elapsed * 0.45) * 0.04 - headGroup.rotation.x) * Math.min(1.0, dt * 6.0);
      headGroup.position.y = Math.sin(elapsed * 1.35) * 0.045;

      haloOuter.rotation.z = elapsed * 0.08;
      haloInner.rotation.z = -elapsed * 0.14;
      ringGroup.rotation.y = headGroup.rotation.y * 0.35;
      ringGroup.rotation.x = headGroup.rotation.x * 0.35;
      ambientDust.rotation.y = elapsed * 0.02;

      if (state.shockwaveTime < 3.0) {
        state.shockwaveTime += dt;
        particleUniforms.uShockTime.value = state.shockwaveTime;
      }
      particleUniforms.uTime.value = elapsed;
      particleUniforms.uMorph.value = state.morphCurrent;
      particleUniforms.uAudioLevel.value = state.audioLevel;
      particleUniforms.uSpeechPhase.value = state.speechPhase;
      particleUniforms.uBlink.value = state.blinkValue;
      particleUniforms.uOverdrive.value = state.overdrive;

      renderer.render(scene, camera);
    }

    window.portrait = { state, setAIState, animate };
    animate();
}
