/* SURV-NET front-end: VRM avatar, procedural walk/gesture, tent and camp props. */
  function avatarVariantFor(meta){
    var c = (meta && meta.climate) || '';
    return /热带|亚热带|红树林|干热河谷|极端热荒漠/.test(c) ? 'hot' : 'cold';
  }

  function ensureAvatar(meta){
    if (!scene || !THREE || !THREE.GLTFLoader || !THREE.VRMLoaderPlugin) return;
    var variant = avatarVariantFor(meta);
    if (avatarVRM && avatarVariant === variant) return;
    if (avatarLoadingVariant === variant) return;
    avatarLoadingVariant = variant;
    var token = ++avatarLoadToken;
    var loader = new THREE.GLTFLoader();
    loader.register(function(parser){ return new THREE.VRMLoaderPlugin(parser); });
    loader.load('/static/avatar/ran_survive_' + variant + '.vrm', function(gltf){
      if (token !== avatarLoadToken) return;
      try {
        var vrm = gltf.userData.vrm;
        if (!vrm) throw new Error('VRM loader returned no VRM');
        var box = new THREE.Box3().setFromObject(vrm.scene);
        var height = Math.max(0.01, box.max.y - box.min.y);
        var sc = 3.6 / height;
        vrm.scene.scale.setScalar(sc);
        vrm.scene.position.set(-((box.min.x + box.max.x) / 2) * sc, -box.min.y * sc,
                               -((box.min.z + box.max.z) / 2) * sc);
        vrm.scene.traverse(function(o){
          if (o.isMesh){ o.frustumCulled = false; o.castShadow = false; o.receiveShadow = false; }
        });
        var bones = {}, rest = {};
        for (var i = 0; i < AV_BONES.length; i++){
          var nm = AV_BONES[i];
          var bn = vrm.humanoid.getNormalizedBoneNode(nm);
          if (bn){ bones[nm] = bn; rest[nm] = bn.quaternion.clone(); }
        }
        if (avatarVRM){
          try {
            avatarRoot.remove(avatarVRM.scene);
            if (THREE.VRMUtils && THREE.VRMUtils.deepDispose) THREE.VRMUtils.deepDispose(avatarVRM.scene);
          } catch(e){}
        }
        avatarRoot.add(vrm.scene);
        avatarVRM = vrm; avatarVariant = variant; avatarBones = bones; avatarRest = rest;
        avatarPhase = 0; avatarWalk = 0; avatarYaw = 0; avatarLastDisp = null; avatarLie = 0; avatarSit = 0;
        avatarHidden = false; avatarHideVersion = -1;
        AV_Y_AXIS = new THREE.Vector3(0, 1, 0);
        AV_LIE_Q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), -Math.PI / 2);
        AV_Q_STAND = new THREE.Quaternion(); AV_Q_TARGET = new THREE.Quaternion();

        avatarSad = 0; avatarLookCur = 0; avatarLookTarget = 0; avatarEyeCur = 0; avatarNextLook = 0;
        avatarBlinkNext = 0; avatarBlinkStart = -999; avatarGreetKey = '';
        if (vrm.expressionManager){
          vrm.expressionManager.setValue('neutral', 1);
          vrm.expressionManager.setValue('sad', 0);
          vrm.expressionManager.setValue('blink', 0);
        }
        if (personMesh) personMesh.visible = false;
        avatarLoadingVariant = '';
        console.log('avatar loaded', variant, 'bones', Object.keys(bones).length);
      } catch(e){
        console.error('avatar setup failed', e);
        avatarLoadingVariant = '';
      }
    }, undefined, function(err){
      console.error('avatar load failed', err);
      avatarLoadingVariant = '';
    });
  }

  function avSet(name, rx, ry, rz){
    var n = avatarBones && avatarBones[name];
    if (!n) return;
    n.quaternion.copy(avatarRest[name]);
    if (rz) n.rotateZ(rz);
    if (rx) n.rotateX(rx);
    if (ry) n.rotateY(ry);
  }

  function avSit(name, rx, ry, rz, k){
    var n = avatarBones && avatarBones[name];
    if (!n || k <= 0.001) return;
    var cur = n.quaternion.clone();
    n.quaternion.copy(avatarRest[name]);
    if (rz) n.rotateZ(rz);
    if (rx) n.rotateX(rx);
    if (ry) n.rotateY(ry);
    var target = n.quaternion.clone();
    n.quaternion.copy(cur);
    n.quaternion.slerp(target, k);
  }

  function avatarAudibleSad(st){
    if (!st) return false;
    var w = st.wearable || {};
    return !!(st.collapsed || st.emergency || st.slow_walk || (st.instruction && st.instruction.level >= 3) ||
              (w.energy !== undefined && w.energy < 30) || (w.fatigue !== undefined && w.fatigue > 70));
  }

  function updateAvatar(dt, now, st){
    if (!avatarVRM || !avatarRoot || !lastT || !disp) return;
    if (avatarHidden && st && (st.pos < st.total - 3 || st.route_version !== avatarHideVersion)){
      avatarHidden = false;
    }
    var N = lastT.meta.size, Hh = lastT.height, MIN_H = lastT.meta.elev_min, CELL = lastT.meta.cell_m;
    var wc = (avatarActions && avatarActions.actions && avatarActions.actions.walkInPlace) || {};
    var gc = (avatarActions && avatarActions.actions && avatarActions.actions.gazeFollow) || {};
    var stepFreq = wc.stepFrequency !== undefined ? wc.stepFrequency : 0.8;
    var stepLen = wc.stepLength !== undefined ? wc.stepLength : 0.36;
    var legLift = wc.legLift !== undefined ? wc.legLift : 0.58;
    var armSwing = wc.armSwing !== undefined ? wc.armSwing : 0.30;
    var bob = wc.bob !== undefined ? wc.bob : 0.03;
    var headAmp = gc.headTurnAmplitude !== undefined ? gc.headTurnAmplitude : 0.33;
    var eyeAmp = gc.eyeAmplitude !== undefined ? gc.eyeAmplitude : 0.65;
    var eyeSens = gc.eyeSensitivity !== undefined ? gc.eyeSensitivity : 11.0;

    var dx = 0, dz = 0, moved = 0;
    if (avatarLastDisp){
      dx = disp.x - avatarLastDisp.x; dz = disp.y - avatarLastDisp.y;
      moved = Math.hypot(dx, dz);
    }
    if (!avatarLastDisp){
      // 首次或换世界：朝路线前方
      var R = lastT.route || [];
      var bi = 0, bd = 1e9;
      for (var i = 0; i < R.length; i++){
        var dd = Math.hypot(R[i][0] - disp.x, R[i][1] - disp.y);
        if (dd < bd){ bd = dd; bi = i; }
      }
      var nxt = R[Math.min(bi + 1, R.length - 1)] || (R[bi] || [disp.x, disp.y]);
      var ex = nxt[0] - disp.x, ez = nxt[1] - disp.y;
      if (Math.hypot(ex, ez) > 0.001) avatarYaw = Math.atan2(ex, ez);
    }
    avatarLastDisp = {x: disp.x, y: disp.y};
    if (moved > 0.0008){
      var ty = Math.atan2(dx, dz);
      var da = Math.atan2(Math.sin(ty - avatarYaw), Math.cos(ty - avatarYaw));
      avatarYaw += da * Math.min(1, dt * 4.5);
    }
    var moving = moved > 0.0008;
    var sosNow = !!(st && (st.collapsed || st.manual_sos || (st.wearable && st.wearable.sos)));
    var campSleep = !!(st && st.camping && st.camped_night && !st.emergency);
    var nightSleep = !!(st && !sosNow && !st.emergency && st.resting && (st.hour < 6 || st.hour > 18.5));
    var sleepNow = !!(campSleep || nightSleep);
    var atCamp = !!(st && st.camping && st.route && st.pos >= st.total - 1);
    var campTent = !!(atCamp && tentReady);
    var sleepTent = !!(sleepNow && !(st && st.camping) && tentReady);
    var restNow = !!(st && !sosNow && ((st.resting && !st.emergency) || campSleep));
    var lieTarget = sosNow ? 1 : 0;
    var sitNow = !!(restNow && !sleepNow && now >= avatarGreetUntil && !avatarHidden);
    avatarRestTent = !!(restNow && !sleepNow && now >= avatarGreetUntil && bottleReady && matReady);
    avatarLie += (lieTarget - avatarLie) * Math.min(1, dt * 5.0);
    avatarSit += ((sitNow ? 1 : 0) - avatarSit) * Math.min(1, dt * 4.5);
    avatarWalk += ((moving ? 1 : 0) - avatarWalk) * Math.min(1, dt * 7.0);
    if (moving) avatarPhase += dt * 2 * Math.PI * stepFreq;
    var sw = Math.sin(avatarPhase), wb = avatarWalk * (1 - avatarLie) * (1 - avatarSit);

    // 定时左右看路（不跟随鼠标）
    if (now > avatarNextLook){
      avatarLookTarget = (avatarLookTarget === 0) ? 1 : -avatarLookTarget;
      avatarNextLook = now + 2.6 + Math.random() * 2.6;
    }
    avatarLookCur += (avatarLookTarget - avatarLookCur) * Math.min(1, dt * 2.2);
    var look = avatarLookCur * (1 - avatarLie);

    // 招呼：接近终点或营地前
    var greet = 0, destNear = false, destKey = '';
    if (st && st.route && st.route.length){
      var endp = st.route[st.route.length - 1];
      var de = Math.hypot(disp.x - endp[0], disp.y - endp[1]);
      var fg = st.final_goal;
      var isFinal = fg && Math.abs(endp[0] - fg[0]) < 0.01 && Math.abs(endp[1] - fg[1]) < 0.01;
      if (de < 4.5 && (isFinal || st.camping)){
        destNear = true;
        destKey = String(st.route_version || 0) + '|' + (st.camping ? 'camp' : 'final');
        if (avatarGreetKey !== destKey){
          avatarGreetKey = destKey;
          avatarGreetStart = now;
          avatarGreetUntil = now + 2.6;
        }
      }
    }
    if (now < avatarGreetUntil){
      var el = now - avatarGreetStart, rem = avatarGreetUntil - now;
      greet = Math.max(0, Math.min(1, el * 4, rem * 4)) * (1 - avatarLie);
    }
    if (!avatarHidden && destNear && avatarGreetKey && now >= avatarGreetUntil){
      avatarHidden = true;
      avatarHideVersion = st.route_version;
    }

    // 表情：中性/难过
    var sadT = avatarAudibleSad(st) ? 1 : 0;
    avatarSad += (sadT - avatarSad) * Math.min(1, dt * 2.0);
    var em = avatarVRM.expressionManager;

    // 身体骨骼
    var legAmp = stepLen * 1.5;
    var liftAmp = legLift * 0.9;
    avSet('leftUpperLeg', (-legAmp * sw) * wb, 0, 0);
    avSet('rightUpperLeg', (legAmp * sw) * wb, 0, 0);
    avSet('leftLowerLeg', Math.max(0, sw + 0.15) * liftAmp * wb, 0, 0);
    avSet('rightLowerLeg', Math.max(0, -sw + 0.15) * liftAmp * wb, 0, 0);
    var armAmp = armSwing;
    // 左右上臂的局部轴镜像；相同方向的局部 Y 旋转才产生前后相反的摆臂。
    var armY = armAmp * sw * wb, armR = -armY;
    // 自然垂臂 + 摆臂
    avSet('leftUpperArm', 0, armY, -1.40);
    avSet('rightUpperArm', 0, armY, 1.40);
    // 手臂略弯
    avSet('leftLowerArm', -0.16 * wb, 0, 0);
    avSet('rightLowerArm', -0.16 * wb, 0, 0);
    // 轻微摆臂/身体前倾
    avSet('spine', 0.035 * wb, 0, 0);
    // 头部自然看路
    avSet('neck', 0, look * headAmp * 0.35, 0);
    avSet('head', 0, look * headAmp * 0.65, 0);
    // 眼睛转动（眼珠灵敏度由 JSON 的 eyeSensitivity 控制）
    var eyeTarget = look * eyeAmp * 0.35;
    avatarEyeCur += (eyeTarget - avatarEyeCur) * Math.min(1, dt * eyeSens);
    avSet('leftEye', 0, avatarEyeCur, 0);
    avSet('rightEye', 0, avatarEyeCur, 0);

    // 坐在地上：屈膝、双脚放平，双手搭在膝盖附近
    if (avatarSit > 0.001){
      avSit('leftUpperLeg', -1.55, 0, -0.08, avatarSit);
      avSit('rightUpperLeg', -1.55, 0, 0.08, avatarSit);
      avSit('leftLowerLeg', 0.05, 0, 0, avatarSit);
      avSit('rightLowerLeg', 0.05, 0, 0, avatarSit);
      avSit('leftFoot', 0.0, 0, 0, avatarSit);
      avSit('rightFoot', 0.0, 0, 0, avatarSit);
      avSit('leftUpperArm', -0.50, 0, -1.18, avatarSit);
      avSit('rightUpperArm', -0.50, 0, 1.18, avatarSit);
      avSit('leftLowerArm', -0.80, 0, 0, avatarSit);
      avSit('rightLowerArm', -0.80, 0, 0, avatarSit);
      avSit('spine', 0.06, 0, 0, avatarSit);
    }

    // 打招呼：抬右手挥动
    if (greet > 0.001){
      var wave = Math.sin(now * 9.0) * 0.24 * greet;
      var rz = 1.40 + (-0.85 - 1.40) * greet + wave;
      avSet('rightUpperArm', armR * (1 - greet) - 0.10 * greet, 0, rz);
      avSet('rightLowerArm', -0.16 * (1 - greet) + (-0.35) * greet, 0, 0);
      avSet('head', 0, look * headAmp * 0.65 + 0.06 * greet, 0);
    }

    if (em){
      em.setValue('neutral', 1 - avatarSad);
      em.setValue('sad', avatarSad);
      // 眨眼
      if (now > avatarBlinkNext){ avatarBlinkStart = now; avatarBlinkNext = now + 2.0 + Math.random() * 4.2; }
      var bl = 0;
      if (now - avatarBlinkStart < 0.14){
        bl = Math.sin(Math.PI * Math.max(0, now - avatarBlinkStart) / 0.14);
      }
      em.setValue('blink', Math.max(bl, avatarLie));
      // 现有语音播报时做简单口型；躺下时不张嘴
      if (now < avatarSpeakingUntil && avatarLie < 0.5){
        em.setValue('aa', 0.35 + 0.30 * Math.abs(Math.sin(now * 13.0)));
      } else {
        em.setValue('aa', 0);
      }
    }

    var ground = heightAtY(lastT, disp.x, disp.y);
    if (avatarLie > 0.01){
      var gx = disp.x - Math.sin(avatarYaw) * 3.2 * avatarLie;
      var gy = disp.y - Math.cos(avatarYaw) * 3.2 * avatarLie;
      var gBack = heightAtY(lastT, gx, gy);
      if (gBack > ground) ground = gBack;
    }
    var bobOff = -(Math.abs(Math.sin(avatarPhase)) * bob * 2.1) * wb + Math.sin(now * 1.7) * 0.012;
    var sitTop = (campMatTop !== null ? campMatTop : ground + 0.224);
    var sitLift = (sitTop - 1.72 - ground) * avatarSit;
    avatarRoot.position.set(disp.x - N/2, ground + bobOff + 0.36 * avatarLie + sitLift, disp.y - N/2);
    AV_Q_STAND.setFromAxisAngle(AV_Y_AXIS, avatarYaw);
    AV_Q_TARGET.copy(AV_Q_STAND);
    if (lieTarget) AV_Q_TARGET.multiply(AV_LIE_Q);
    avatarRoot.quaternion.slerp(AV_Q_TARGET, Math.min(1, dt * 6.0));
    avatarRoot.visible = !view2d && (sosNow || (!avatarHidden && !campTent && !sleepTent));
    avatarVRM.update(dt);
  }

  function updateTent(st, now){
    if (!tentRoot) return;
    var sosNow = !!(st && (st.collapsed || st.manual_sos || (st.wearable && st.wearable.sos)));
    var valid = !!(st && st.route && st.route.length && lastT);
    var campSleep = !!(st && st.camping && st.camped_night && !st.emergency);
    var nightSleep = !!(st && !sosNow && !st.emergency && st.resting && (st.hour < 6 || st.hour > 18.5));
    var sleepNow = !!(campSleep || nightSleep);
    var atCamp = !!(st && st.camping && st.route && st.pos >= st.total - 1);
    var tentWant = !!(valid && !sosNow && tentReady && (avatarHidden || atCamp || (sleepNow && !(st && st.camping))));
    var propsWant = !!(valid && !sosNow && bottleReady && matReady && avatarRestTent && !avatarHidden && !sleepNow);
    if (!tentWant && !propsWant){
      tentRoot.visible = false;
      if (bottleRoot) bottleRoot.visible = false;
      if (matRoot) matRoot.visible = false;
      return;
    }
    var N = lastT.meta.size;
    // Once the camp is established, never follow the interpolated avatar
    // position: the tent must stay on the camp route endpoint.
    var campMode = !!(st && (st.camping || st.camped_night));
    var target = (avatarHidden || campMode) ? st.route[st.route.length - 1] : [disp.x, disp.y];
    // The avatar still interpolates its display position after a rest begins.
    // Props must sit on the server's actual rest cell, not chase that easing.
    var propTarget = (st && st.x !== undefined) ? [st.x, st.y] : target;
    var yaw = avatarYaw + Math.PI;
    var sc = 2.1;
    var fx = Math.sin(yaw), fz = Math.cos(yaw), rx = fz, rz = -fx;
    if (tentWant){
      // 帐篷实际占地 = 模型底面尺寸 * 缩放（含底布边缘）
      var sx = 1.18 * sc, sz = 1.48 * sc;
      var gy = -1e9;
      for (var ix = -1; ix <= 1; ix++){
        for (var iz = -1; iz <= 1; iz++){
          var ox = rx * (ix * sx) + fx * (iz * sz);
          var oz = rz * (ix * sx) + fz * (iz * sz);
          var h = heightAtY(lastT, target[0] + ox, target[1] + oz);
          if (h > gy) gy = h;
        }
      }
      tentRoot.position.set(target[0] - N / 2, gy + 0.12, target[1] - N / 2);
      tentRoot.rotation.y = yaw;
      tentRoot.scale.setScalar(sc);
      tentRoot.visible = !view2d;
    } else {
      tentRoot.visible = false;
    }
    if (bottleRoot && bottleReady && propsWant){
      var bx0 = propTarget[0] + (rx * 0.78 + fx * 0.55) * sc;
      var bz0 = propTarget[1] + (rz * 0.78 + fz * 0.55) * sc;
      var by0 = heightAtY(lastT, bx0, bz0);
      bottleRoot.position.set(bx0 - N / 2, by0, bz0 - N / 2);
      bottleRoot.rotation.y = yaw - 0.35;
      bottleRoot.scale.setScalar(sc);
      bottleRoot.visible = !view2d;
    } else if (bottleRoot){
      bottleRoot.visible = false;
    }
    if (matRoot && matReady && propsWant){
      var mcx = propTarget[0];
      var mcz = propTarget[1];
      var mgy = -1e9;
      for (var mix = -1; mix <= 1; mix++){
        for (var miz = -1; miz <= 1; miz++){
          var mox = rx * (mix * 0.30 * sc) + fx * (miz * 0.90 * sc);
          var moz = rz * (mix * 0.30 * sc) + fz * (miz * 0.90 * sc);
          var mh = heightAtY(lastT, mcx + mox, mcz + moz);
          if (mh > mgy) mgy = mh;
        }
      }
      matRoot.position.set(mcx - N / 2, mgy + 0.06, mcz - N / 2);
      matRoot.rotation.y = yaw;
      matRoot.scale.setScalar(sc);
      matRoot.visible = !view2d;
      campMatTop = mgy + 0.06 + 0.078 * sc;
    } else if (matRoot){
      matRoot.visible = false;
    }
  }

  function placePerson(st){
    if (!lastT || !st || st.x === undefined) return;
    var M = lastT.meta, N = M.size, Hh = lastT.height, MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6;
    if (!personMesh){
      personMesh = new THREE.Mesh(new THREE.SphereGeometry(1.5, 14, 12),
                     new THREE.MeshBasicMaterial({ color: 0x4aa8ff }));
      scene.add(personMesh);
    }
    dispTarget = {x: st.x, y: st.y};
    if (!disp) disp = {x: st.x, y: st.y};
    if (st.resting || st.camped_night || st.collapsed) {
      // Resting/sleeping is anchored to the server's cell; do not let the
      // sitting avatar chase the still-easing display position.
      disp = {x: st.x, y: st.y};
    }
  }
