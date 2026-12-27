const stage = document.querySelector('[data-digital-core]');

if (stage) {
  const canvas = stage.querySelector('[data-digital-core-canvas]');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const saveData = Boolean(navigator.connection && navigator.connection.saveData);

  const useFallback = () => {
    stage.classList.add('digital-core--fallback');
    stage.classList.remove('is-ready');
  };

  const start = async () => {
    if (!canvas || reducedMotion.matches || saveData || !window.WebGLRenderingContext) {
      useFallback();
      return;
    }

    try {
      const THREE = await import('https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js');

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
      camera.position.set(0, 0, 8.5);

      const renderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: window.devicePixelRatio < 2,
        powerPreference: 'high-performance',
      });
      renderer.setClearColor(0x000000, 0);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.18;

      const coreGroup = new THREE.Group();
      scene.add(coreGroup);

      const ambient = new THREE.AmbientLight(0x7dbdff, 0.72);
      scene.add(ambient);

      const keyLight = new THREE.PointLight(0x59a8ff, 55, 18, 2);
      keyLight.position.set(4.5, 3.5, 5.5);
      scene.add(keyLight);

      const rimLight = new THREE.PointLight(0x0b6ee8, 34, 18, 2);
      rimLight.position.set(-4.5, -2.5, 3.5);
      scene.add(rimLight);

      const coreGeometry = new THREE.IcosahedronGeometry(1.45, 3);
      const coreMaterial = new THREE.MeshStandardMaterial({
        color: 0x064f9d,
        emissive: 0x032e63,
        emissiveIntensity: 0.9,
        metalness: 0.72,
        roughness: 0.24,
        transparent: true,
        opacity: 0.92,
      });
      const core = new THREE.Mesh(coreGeometry, coreMaterial);
      coreGroup.add(core);

      const shellGeometry = new THREE.IcosahedronGeometry(1.78, 2);
      const shellMaterial = new THREE.MeshBasicMaterial({
        color: 0x69b2ff,
        wireframe: true,
        transparent: true,
        opacity: 0.17,
        blending: THREE.AdditiveBlending,
      });
      const shell = new THREE.Mesh(shellGeometry, shellMaterial);
      coreGroup.add(shell);

      const innerShellGeometry = new THREE.IcosahedronGeometry(1.58, 1);
      const innerShellMaterial = new THREE.MeshBasicMaterial({
        color: 0xc4e2ff,
        wireframe: true,
        transparent: true,
        opacity: 0.08,
      });
      const innerShell = new THREE.Mesh(innerShellGeometry, innerShellMaterial);
      coreGroup.add(innerShell);

      const ringMaterial = new THREE.MeshBasicMaterial({
        color: 0x5aa9ff,
        transparent: true,
        opacity: 0.24,
        blending: THREE.AdditiveBlending,
      });

      const ringOne = new THREE.Mesh(new THREE.TorusGeometry(2.22, 0.012, 8, 180), ringMaterial);
      ringOne.rotation.x = Math.PI * 0.66;
      ringOne.rotation.z = Math.PI * 0.12;
      coreGroup.add(ringOne);

      const ringTwo = new THREE.Mesh(new THREE.TorusGeometry(2.65, 0.009, 8, 180), ringMaterial.clone());
      ringTwo.material.opacity = 0.12;
      ringTwo.rotation.y = Math.PI * 0.62;
      ringTwo.rotation.z = Math.PI * -0.16;
      coreGroup.add(ringTwo);

      const nodeGroup = new THREE.Group();
      coreGroup.add(nodeGroup);

      const nodePositions = [
        new THREE.Vector3(-3.1, 1.55, 0.35),
        new THREE.Vector3(3.18, 1.25, -0.2),
        new THREE.Vector3(2.32, -2.18, 0.55),
      ];

      const nodeMaterial = new THREE.MeshStandardMaterial({
        color: 0x71b7ff,
        emissive: 0x0b6ee8,
        emissiveIntensity: 1.5,
        metalness: 0.5,
        roughness: 0.18,
      });

      const lineMaterial = new THREE.LineBasicMaterial({
        color: 0x4c9ff7,
        transparent: true,
        opacity: 0.32,
        blending: THREE.AdditiveBlending,
      });

      nodePositions.forEach((position, index) => {
        const node = new THREE.Mesh(new THREE.SphereGeometry(index === 2 ? 0.18 : 0.16, 28, 28), nodeMaterial.clone());
        node.material.emissiveIntensity = 1.2 + index * 0.16;
        node.position.copy(position);
        nodeGroup.add(node);

        const lineGeometry = new THREE.BufferGeometry().setFromPoints([
          new THREE.Vector3(0, 0, 0),
          position,
        ]);
        const line = new THREE.Line(lineGeometry, lineMaterial.clone());
        line.material.opacity = 0.25 + index * 0.04;
        nodeGroup.add(line);

        const halo = new THREE.Mesh(
          new THREE.RingGeometry(0.25, 0.27, 40),
          new THREE.MeshBasicMaterial({
            color: 0x76bbff,
            transparent: true,
            opacity: 0.26,
            side: THREE.DoubleSide,
            blending: THREE.AdditiveBlending,
          }),
        );
        halo.position.copy(position);
        halo.lookAt(camera.position);
        nodeGroup.add(halo);
      });

      const particleCount = 560;
      const positions = new Float32Array(particleCount * 3);
      const sizes = new Float32Array(particleCount);
      for (let index = 0; index < particleCount; index += 1) {
        const radius = 2.2 + Math.random() * 3.7;
        const theta = Math.random() * Math.PI * 2;
        const phi = Math.acos(2 * Math.random() - 1);
        positions[index * 3] = radius * Math.sin(phi) * Math.cos(theta);
        positions[index * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta);
        positions[index * 3 + 2] = radius * Math.cos(phi) * 0.65;
        sizes[index] = 0.4 + Math.random() * 0.8;
      }

      const particleGeometry = new THREE.BufferGeometry();
      particleGeometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      particleGeometry.setAttribute('size', new THREE.BufferAttribute(sizes, 1));
      const particleMaterial = new THREE.PointsMaterial({
        color: 0x6cb3ff,
        size: 0.025,
        transparent: true,
        opacity: 0.5,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
      const particles = new THREE.Points(particleGeometry, particleMaterial);
      scene.add(particles);

      const pointer = { x: 0, y: 0 };
      const pointerTarget = { x: 0, y: 0 };
      let active = true;
      let animationFrame = 0;
      const clock = new THREE.Clock();

      const updateSize = () => {
        const bounds = stage.getBoundingClientRect();
        const width = Math.max(1, bounds.width);
        const height = Math.max(1, bounds.height);
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
        camera.position.z = width < 650 ? 9.7 : 8.5;
      };

      const resizeObserver = new ResizeObserver(updateSize);
      resizeObserver.observe(stage);
      updateSize();

      const updatePointer = (event) => {
        const bounds = stage.getBoundingClientRect();
        pointerTarget.x = ((event.clientX - bounds.left) / Math.max(1, bounds.width) - 0.5) * 0.72;
        pointerTarget.y = ((event.clientY - bounds.top) / Math.max(1, bounds.height) - 0.5) * 0.5;
      };
      stage.addEventListener('pointermove', updatePointer, { passive: true });
      stage.addEventListener('pointerleave', () => {
        pointerTarget.x = 0;
        pointerTarget.y = 0;
      }, { passive: true });

      const render = () => {
        if (!active) return;
        const elapsed = clock.getElapsedTime();
        pointer.x += (pointerTarget.x - pointer.x) * 0.035;
        pointer.y += (pointerTarget.y - pointer.y) * 0.035;

        core.rotation.x = elapsed * 0.09 + pointer.y * 0.24;
        core.rotation.y = elapsed * 0.15 + pointer.x * 0.4;
        shell.rotation.x = -elapsed * 0.055 + pointer.y * 0.16;
        shell.rotation.y = elapsed * 0.08 + pointer.x * 0.25;
        innerShell.rotation.x = elapsed * 0.1;
        innerShell.rotation.z = -elapsed * 0.08;
        ringOne.rotation.z = elapsed * 0.06 + Math.PI * 0.12;
        ringTwo.rotation.x = elapsed * -0.045;
        nodeGroup.rotation.y = Math.sin(elapsed * 0.22) * 0.07 + pointer.x * 0.08;
        particles.rotation.y = elapsed * 0.012;
        particles.rotation.x = Math.sin(elapsed * 0.08) * 0.06;
        coreGroup.position.y = Math.sin(elapsed * 0.65) * 0.09;
        coreGroup.rotation.z = pointer.x * -0.08;

        renderer.render(scene, camera);
        animationFrame = window.requestAnimationFrame(render);
      };

      const stageObserver = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          const shouldRun = entry.isIntersecting && !document.hidden;
          if (shouldRun && !active) {
            active = true;
            clock.start();
            render();
          } else if (!shouldRun && active) {
            active = false;
            window.cancelAnimationFrame(animationFrame);
          }
        });
      }, { threshold: 0.05 });
      stageObserver.observe(stage);

      document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
          active = false;
          window.cancelAnimationFrame(animationFrame);
        } else {
          active = true;
          clock.start();
          render();
        }
      });

      stage.classList.add('is-ready');
      render();
    } catch (error) {
      console.warn('DigiNorth Digital Core could not start. Falling back to the static experience.', error);
      useFallback();
    }
  };

  start();
}
