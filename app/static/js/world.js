/* SURV-NET front-end: Three.js scene, terrain, route arrows, 2D map and beast markers. */
  if (typeof THREE === 'undefined') {
    document.getElementById('err').style.display = 'block';
    document.getElementById('err').textContent = 'three.js 没加载出来（CDN 不通？检查网络）';
    throw new Error('three.js not loaded');
  }
  var scene, camera, renderer, controls, mesh = null, blockGroup = null, routeGroup = null, hazardGroup = null, infraGroup = null, personMesh = null, goalMesh = null;
  var tentRoot = null, tentReady = false, bottleRoot = null, bottleReady = false, matRoot = null, matReady = false, campMatTop = null;
  var avatarRoot = null, avatarVRM = null, avatarVariant = '', avatarLoadingVariant = '', avatarLoadToken = 0;
  var avatarActions = null, avatarBones = null, avatarRest = {};
  var avatarYaw = 0, avatarLastDisp = null, avatarPhase = 0, avatarWalk = 0, avatarLie = 0, avatarSit = 0;
  var avatarHidden = false, avatarHideVersion = -1, avatarRestTent = false;
  var AV_Y_AXIS = null, AV_LIE_Q = null, AV_Q_STAND = null, AV_Q_TARGET = null;
  var avatarLookTarget = 0, avatarLookCur = 0, avatarEyeCur = 0, avatarNextLook = 0, avatarBlinkNext = 0, avatarBlinkStart = -999;
  var avatarSad = 0, avatarGreetKey = '', avatarGreetStart = -999, avatarGreetUntil = 0, avatarSpeakingUntil = 0;
  var lastT = null, colorMode = 'elev', hazardOn = false, hydroOn = false, infraOn = false, lastRouteVersion = null;
  var fpMode = false, view2d = false, lastST = null;
  var routeFlowMat = null;
  var disp = null, dispTarget = null;
  var followAng = null, followLook = null, followSnap = false;
  var rainPoints = null, snowPoints = null, dustPoints = null, rainVel = null, snowVel = null, dustVel = null, beastMeshes = [];
  var sunLight = null, hemiLight = null, skyCanvas = null, skyCtx = null, skyTex = null;
  var PRECIP_H = 260, PRECIP_XZ = 240, windNow = 0, RAIN_N = 6000, SNOW_N = 4000;
  var HAZ_COLORS = [[0,0,0],[255,92,46],[180,86,214],[255,206,64]];
  var ELEV_BANDS = [[58,110,66],[96,138,74],[140,156,84],[178,172,104],[200,180,120],[196,162,116],[168,132,96],[138,116,92],[160,150,140],[232,230,224]];
  function elevColor(f){ var i = Math.min(ELEV_BANDS.length - 1, Math.max(0, Math.floor(f * ELEV_BANDS.length))); return ELEV_BANDS[i]; }
  function srgb2lin(v){ v = v / 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }

  function init(){
    scene = new THREE.Scene();
    avatarRoot = new THREE.Group(); avatarRoot.name = 'survivor'; scene.add(avatarRoot);
    tentRoot = new THREE.Group(); tentRoot.name = 'tent'; tentRoot.visible = false; scene.add(tentRoot);
    var tentLoader = new THREE.GLTFLoader();
    tentLoader.load('/static/models/tent.glb', function(gltf){
      gltf.scene.traverse(function(o){ if (o.isMesh){ o.frustumCulled = false; } });
      tentRoot.add(gltf.scene);
      var tl = new THREE.PointLight(0xffb25e, 2.5, 22, 2.0);
      tl.position.set(0.84, 0.26, 1.98);
      tentRoot.add(tl);
      tentReady = true;
      console.log('tent loaded');
    }, undefined, function(e){ console.error('tent load failed', e); });
    bottleRoot = new THREE.Group(); bottleRoot.name = 'waterBottle'; bottleRoot.visible = false; scene.add(bottleRoot);
    var bottleLoader = new THREE.GLTFLoader();
    bottleLoader.load('/static/models/water_bottle.glb', function(gltf){
      gltf.scene.traverse(function(o){ if (o.isMesh){ o.frustumCulled = false; } });
      bottleRoot.add(gltf.scene);
      bottleReady = true;
      console.log('bottle loaded');
    }, undefined, function(e){ console.error('bottle load failed', e); });
    matRoot = new THREE.Group(); matRoot.name = 'campMat'; matRoot.visible = false; scene.add(matRoot);
    var matLoader = new THREE.GLTFLoader();
    matLoader.load('/static/models/camp_mat.glb', function(gltf){
      gltf.scene.traverse(function(o){ if (o.isMesh){ o.frustumCulled = false; } });
      matRoot.add(gltf.scene);
      matReady = true;
      console.log('mat loaded');
    }, undefined, function(e){ console.error('mat load failed', e); });
    skyCanvas = document.createElement('canvas'); skyCanvas.width = 2; skyCanvas.height = 256;
    skyCtx = skyCanvas.getContext('2d');
    skyTex = new THREE.CanvasTexture(skyCanvas);
    scene.background = skyTex;
    scene.fog = new THREE.Fog(0x9fc4e8, 520, 1200);
    rainPoints = makePrecip(RAIN_N, 0x9fc8ff, 0.6, 90, 170);
    snowPoints = makePrecip(SNOW_N, 0xffffff, 0.9, 18, 45);
    dustPoints = makePrecip(3000, 0xc2a269, 0.5, 3, 9);
    camera = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 0.5, 6000);
    camera.position.set(-280, 250, 330);
    renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(innerWidth, innerHeight);
    document.getElementById('app').appendChild(renderer.domElement);
    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true; controls.dampingFactor = 0.06;
    controls.target.set(0, 40, 0);
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.minDistance = 6; controls.maxDistance = 900;
    hemiLight = new THREE.HemisphereLight(0xa8c8ff, 0x1a2030, 0.9);
    scene.add(hemiLight);
    sunLight = new THREE.DirectionalLight(0xfff2d8, 1.0);
    sunLight.position.set(-250, 500, 160); scene.add(sunLight);
    var fill = new THREE.DirectionalLight(0x6f8fff, 0.35);
    fill.position.set(320, 200, -240); scene.add(fill);
    setInterval(function(){ /* resize guard */ }, 100000);
  }

  function gcard(k, v, wide){ return '<div class="env-card' + (wide ? ' wide' : '') + '"><div class="k">' + k + '</div><div class="v">' + v + '</div></div>'; }

  function build(T){
    var M = T.meta, N = M.size, Hh = T.height, R = T.river_mask, L = T.lake_mask,
        SEA = T.sea_mask, BIO = T.biome, BCOL = T.biome_colors, VEG = T.veg_cover;
    var MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6;
    if (mesh){
      scene.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose();
    }
    var pos = new Float32Array(N * N * 3), col = new Float32Array(N * N * 3), idx = [];
    for (var iy = 0; iy < N; iy++){
      for (var ix = 0; ix < N; ix++){
        var i = iy * N + ix, h = Hh[i];
        pos[i*3] = (ix - N/2); pos[i*3+1] = (h - MIN_H) / CELL * VEX; pos[i*3+2] = (iy - N/2);
        var c;
        if (SEA && SEA[i]) c = [30, 80, 150];
        else if (L[i]) c = [30, 70, 150];
        else if (R[i]) c = [40, 130, 230];
        else if (colorMode === 'elev') c = elevColor((h - MIN_H) / Math.max(M.elev_max - MIN_H, 1));
        else { c = BCOL[BIO[i]]; if (VEG && BIO[i] !== 11) { var v = VEG[i] / 100; c = [c[0]*v + 118*(1-v), c[1]*v + 108*(1-v), c[2]*v + 98*(1-v)]; } }
        if (hazardOn && T.hazard_risk && T.hazard_risk[i] > 18){
          var ht = T.hazard_type[i], hc = HAZ_COLORS[ht] || HAZ_COLORS[1];
          var a = Math.min(0.85, T.hazard_risk[i] / 100 * 1.3);
          c = [c[0]*(1-a)+hc[0]*a, c[1]*(1-a)+hc[1]*a, c[2]*(1-a)+hc[2]*a];
        }
        if (hydroOn){
          if (T.flood_risk && T.flood_risk[i] > 12){
            var fa = Math.min(0.6, T.flood_risk[i] / 100);
            c = [c[0]*(1-fa)+70*fa, c[1]*(1-fa)+160*fa, c[2]*(1-fa)+225*fa];
          } else if (T.wetland && T.wetland[i]){
            c = [c[0]*0.5+70*0.5, c[1]*0.5+130*0.5, c[2]*0.5+120*0.5];
          }
        }
        col[i*3] = srgb2lin(c[0]); col[i*3+1] = srgb2lin(c[1]); col[i*3+2] = srgb2lin(c[2]);
      }
    }
    for (var jy = 0; jy < N - 1; jy++){
      for (var jx = 0; jx < N - 1; jx++){
        var a = jy*N + jx, b = a+1, c2 = a+N, d = c2+1;
        idx.push(a, c2, b, b, c2, d);
      }
    }
    var geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    geo.setIndex(idx); geo.computeVertexNormals();
    var mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, metalness: 0, side: THREE.DoubleSide });
    mesh = new THREE.Mesh(geo, mat);
    scene.add(mesh);
    buildBlock(T);
    drawRoute(T);
    buildHazard(T);
    buildInfra(T);

    (function(){
      var cs = M.climate_summary || {};
      var windName = {eastasia:'东亚季风', southasia:'南亚季风', seasia:'东南亚季风', australia:'澳洲季风', trade:'信风带', westerly:'西风带', polar:'极地东风带'}[cs.regime] || cs.regime || '';
      var h = '<div class="env-grid">' +
        gcard('地点', '#' + M.preset_id + ' ' + M.preset_name, true) +
        gcard('气候', M.climate) + gcard('难度', '★'.repeat(M.difficulty || 0)) +
        gcard('种子', M.seed) + gcard('海拔', M.elev_min + '–' + M.elev_max + ' m') +
        gcard('范围', (M.extent_m || 10000) / 1000 + ' km × ' + (M.extent_m || 10000) / 1000 + ' km') +
        gcard('网格', M.size + ' × ' + M.size) + '</div>';
      if (cs.temp_min !== undefined){
        h += '<div class="env-sec">气候</div><div class="env-grid">' +
          gcard('年均温', cs.temp_min + '~' + cs.temp_max + ' ℃') +
          gcard('降水', cs.precip_min + '~' + cs.precip_max + ' mm') +
          gcard('风带/季风', windName || '—') +
          gcard('月份', cs.month + ' 月') +
          gcard('来向/风速', cs.wind_dir + '° · ' + cs.wind_speed + ' m/s') +
          gcard('日较差', '≤ ' + cs.diurnal_max + ' ℃') +
          (cs.rock ? gcard('岩性', cs.rock + '（灾害 ×' + cs.hazard_factor + '）') : '') +
          (cs.wind_risk_share > 0 ? gcard('大风风险区', cs.wind_risk_share + ' %') : '') +
          '</div>';
      }
      if (hazardOn){
        h += '<div class="env-sec">标记</div><div class="env-grid">' + gcard('无人机标出危险点', (T.hazard_points || []).length + ' 处') + '</div>';
      }
      if (T.route_stats && T.route_stats.dist_km){
        h += '<div class="env-sec">路线</div><div class="env-grid">' +
          gcard('距离', T.route_stats.dist_km + ' km') +
          gcard('爬升', T.route_stats.climb_m + ' m') +
          gcard('预计', T.route_stats.time_min + ' 分钟') + '</div>';
      }
      document.getElementById('meta').innerHTML = h;
    })();
    updatePreview();
    var b2 = document.getElementById('v2d-bg'); if (b2) b2.setAttribute('href', '/static/preview.png?t=' + Date.now());
    lastT = T;
    avatarLastDisp = null;
    ensureAvatar(T.meta);
    lastRouteVersion = (T.route_version !== undefined ? T.route_version : null);
    updateLegend();
    fetchEnv();
  }

  function drawRoute(T){
    routeFlowMat = null;
    goalMesh = null;
    if (routeGroup){
      scene.remove(routeGroup);
      routeGroup.traverse(function(o){ if (o.geometry) o.geometry.dispose(); if (o.material){ if (o.material.map) o.material.map.dispose(); o.material.dispose(); } });
      routeGroup = null;
    }
    var R = T.route;
    if (!R || !R.length) return;
    var M = T.meta, Hh = T.height, MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6, N = M.size;
    var pts = [];
    for (var i = 0; i < R.length; i++){
      var ix = R[i][0], iy = R[i][1], idx = iy * N + ix;
      pts.push(new THREE.Vector3(ix - N/2, (Hh[idx] - MIN_H) / CELL * VEX + 2.2, iy - N/2));
    }
    var ribbon = null;
    if (pts.length > 1){
      var rpos = [], ruv = [], ridx = [], rdist = 0;
      for (var ri = 0; ri < pts.length; ri++){
        var p = pts[ri];
        if (ri > 0) rdist += Math.hypot(pts[ri].x - pts[ri-1].x, pts[ri].z - pts[ri-1].z);
        var pv = pts[Math.max(0, ri - 1)], nx2 = pts[Math.min(pts.length - 1, ri + 1)];
        var ddx = nx2.x - pv.x, ddz = nx2.z - pv.z;
        var ddl = Math.hypot(ddx, ddz) || 1;
        ddx /= ddl; ddz /= ddl;
        var w2 = 0.75;
        rpos.push(p.x - ddz * w2, p.y - 0.1, p.z + ddx * w2);
        rpos.push(p.x + ddz * w2, p.y - 0.1, p.z - ddx * w2);
        var ru = rdist / 6.0;
        ruv.push(ru, 0, ru, 1);
        if (ri < pts.length - 1){
          var a0 = ri * 2, b0 = ri * 2 + 1, c0 = (ri + 1) * 2, d0 = (ri + 1) * 2 + 1;
          ridx.push(a0, b0, c0, b0, d0, c0);
        }
      }
      var rg = new THREE.BufferGeometry();
      rg.setAttribute('position', new THREE.Float32BufferAttribute(rpos, 3));
      rg.setAttribute('uv', new THREE.Float32BufferAttribute(ruv, 2));
      rg.setIndex(ridx);
      var cvs = document.createElement('canvas'); cvs.width = 64; cvs.height = 64;
      var g2 = cvs.getContext('2d');
      g2.clearRect(0, 0, 64, 64);
      g2.strokeStyle = '#ffffff'; g2.lineWidth = 12; g2.lineCap = 'round'; g2.lineJoin = 'round';
      g2.beginPath(); g2.moveTo(14, 10); g2.lineTo(42, 32); g2.lineTo(14, 54); g2.stroke();
      var tex = new THREE.CanvasTexture(cvs);
      tex.wrapS = THREE.RepeatWrapping; tex.wrapT = THREE.ClampToEdgeWrapping;
      routeFlowMat = new THREE.MeshBasicMaterial({map: tex, color: 0xffc49a, transparent: true,
                           opacity: 0.5, side: THREE.DoubleSide, depthWrite: false});
      ribbon = new THREE.Mesh(rg, routeFlowMat);
      ribbon.renderOrder = 3;
    }
    var gg = new THREE.Mesh(new THREE.SphereGeometry(1.6, 16, 12),
             new THREE.MeshBasicMaterial({ color: 0xffd23a }));
    gg.position.copy(pts[pts.length - 1]);
    goalMesh = gg;
    routeGroup = new THREE.Group();
    routeGroup.add(gg);
    if (ribbon) routeGroup.add(ribbon);
    scene.add(routeGroup);
  }

  function placeBeast(st){
    if (!lastT) return;
    var list = (st && st.beasts) ? st.beasts : ((st && st.beast) ? [st.beast] : []);
    var M = lastT.meta, N = M.size, Hh = lastT.height, MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6;
    for (var i = 0; i < list.length; i++){
      if (!beastMeshes[i]){
        beastMeshes[i] = new THREE.Mesh(new THREE.SphereGeometry(1.8, 14, 12),
                          new THREE.MeshBasicMaterial({ color: 0xff2d2d }));
        scene.add(beastMeshes[i]);
      }
      var b = list[i];
      var idx = b.y * N + b.x;
      beastMeshes[i].visible = true;
      beastMeshes[i].position.set(b.x - N/2, (Hh[idx] - MIN_H) / CELL * VEX + 7, b.y - N/2);
    }
    for (var k = list.length; k < beastMeshes.length; k++) beastMeshes[k].visible = false;
  }

  var AV_BONES = ['hips', 'spine', 'chest', 'neck', 'head', 'leftEye', 'rightEye',
    'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'rightUpperLeg', 'rightLowerLeg', 'rightFoot',
    'leftUpperArm', 'leftLowerArm', 'leftHand', 'rightUpperArm', 'rightLowerArm', 'rightHand'];
