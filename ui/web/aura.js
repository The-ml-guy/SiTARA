// Draw the light field once at high resolution. CSS moves the transparent layers.
(() => {
  const sky = document.getElementById('sky');
  const art = document.getElementById('art');
  const aura = document.getElementById('aura');
  const tau = Math.PI * 2;
  const {sin, cos, pow} = Math;
  function randomSource(seed) {
    return () => {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
  }

  function glow(ctx, x, y, radius, color) {
    const paint = ctx.createRadialGradient(x,y,0,x,y,radius);
    paint.addColorStop(0,color);
    paint.addColorStop(1,'transparent');
    ctx.fillStyle = paint;
    ctx.fillRect(x-radius,y-radius,2*radius,2*radius);
  }

  function drawSky() {
    const random = randomSource(414);
    const w = innerWidth, h = innerHeight;
    const ratio = Math.min(devicePixelRatio, 2);
    sky.width = w * ratio;
    sky.height = h * ratio;
    const ctx = sky.getContext('2d');
    ctx.scale(ratio, ratio);
    const rect = art.getBoundingClientRect();
    const center = rect.height ? rect.top + rect.height/2 : h*.39;
    ctx.globalCompositeOperation = 'lighter';
    for(let i=0; i<w*h/830; i++) {
      const x = random()*w, y=random()*h;
      const scale = pow(random(), 6);
      ctx.fillStyle = 'rgba(202,204,255,'+(.15+scale*.59)+')';
      ctx.beginPath();
      ctx.arc(x,y,.4+scale*.68,0,tau);
      ctx.fill();
      if(scale > .93) glow(ctx,x,y,5,'#867aff88');
    }

    // Two asymmetrical folds in a field of fine points.
    for(const side of [-1,1]) {
      ctx.save();
      ctx.translate(w/2,center);
      ctx.scale(side,1);
      const amplitude = Math.min(1,h/790,w/900);
      const color = side === 1 ? '147,103,252' : '93,122,255';
      const width = w*.5;
      const wave = (t,v) => amplitude * (
        sin(t*6 + v*1.7 + side*.5)*t*92 + t*(v-.5)*190
        + sin(t*10 - v*4 + side)*32 - side*18);
      const paint = ctx.createLinearGradient(0,0,width,0);
      paint.addColorStop(0,'transparent');
      paint.addColorStop(.36,'rgba('+color+',.032)');
      paint.addColorStop(.82,'rgba('+color+',.11)');
      paint.addColorStop(1,'rgba('+color+',.045)');
      ctx.strokeStyle = paint;
      for(let k=0;k<82;k++) {
        const v=k/82;
        ctx.lineWidth = k%13===0 ? .85 : .35;
        ctx.beginPath();
        for(let x=0;x<=width+4;x+=4) ctx.lineTo(x,wave(x/width,v));
        ctx.stroke();
      }
      for(let i=0;i<width*18;i++) {
        const t = random();
        const y = wave(t,random()) + (random()-.5)*(pow(random(),4)*225+10);
        const light=pow(random(),3);
        ctx.fillStyle = 'rgba('+color+','+(t*(.14+light*.74))+')';
        const size = .55+light*.95;
        ctx.fillRect(t*width,y,size,size);
      }
      glow(ctx,width*.77,wave(.77,.42),width*.42,side===1?'#52179848':'#243dc23d');
      ctx.restore();
    }
  }

  function drawPlasma(id, secondary) {
    const ctx = document.getElementById(id).getContext('2d');
    const random = randomSource(secondary ? 456 : 98);
    ctx.translate(480,480);
    ctx.globalCompositeOperation = 'lighter';
    if(!secondary) {
      glow(ctx,0,-5,460,'#4724ff88');
      glow(ctx,-134,-122,260,'#007aff95');
      glow(ctx,114,121,260,'#a617ff8c');
      const glass = ctx.createRadialGradient(0,0,0,0,0,274);
      glass.addColorStop(0,'#070626');
      glass.addColorStop(.52,'#201064');
      glass.addColorStop(.8,'#3515a3');
      glass.addColorStop(.94,'#4232ba');
      glass.addColorStop(1,'#120e5666');
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = glass;
      ctx.beginPath();
      ctx.arc(0,0,274,0,tau);
      ctx.fill();
      ctx.globalCompositeOperation = 'lighter';
    }
    const spectrum = ctx.createLinearGradient(-218,-220,205,241);
    const colors = secondary ? ['#5ecbff','#627aff','#a977ff','#ff74e0'] :
      ['#48faff','#3266ff','#7636ff','#f176ff','#7952ff'];
    colors.forEach((color,i) => spectrum.addColorStop(i/(colors.length-1),color));
    ctx.strokeStyle = spectrum;
    ctx.fillStyle = spectrum;
    // Ribbons have a different phase, thickness and depth at every angle.
    const bands = secondary ? [[2.8,3,216,55],[4.1,2,240,32]] :
      [[0,2,223,58],[2,3,232,44],[4.9,2,198,69],[1,4,266,15]];
    for (const [phase,freq,radius,span] of bands) {
      function point(t,v) {
        const fold = sin(t*freq+phase+v*1.9) * .64 + cos(t*3-phase-v*2.3)*.34;
        const r = radius + span*(fold + .48*v) + 5*sin(7*t+v*4+phase);
        return [r*cos(t),r*sin(t)];
      }
      for(let i=0;i<=122;i++) {
        const v = -cos(Math.PI*i/122);
        ctx.beginPath();
        for(let k=0;k<440;k++) ctx.lineTo(...point(k*tau/440,v));
        ctx.closePath();
        ctx.globalAlpha = (secondary ? .039 : .072) * (.7+random());
        ctx.lineWidth = i%10===0 ? 2.7 : 1.05;
        ctx.stroke();
        if (i%5===0) {
          ctx.globalAlpha = secondary ? .009 : .019;
          ctx.lineWidth = 22;
          ctx.stroke();
        }
      }
      for (let i=0;i<9500;i++) {
        const [x,y]=point(tau*random(),random()*2-1);
        const scatter = pow(random(),5)*70+3;
        ctx.globalAlpha = (secondary ? .32 : .62)*random();
        const size = .8+random()*1.8;
        ctx.fillRect(x+(random()-.5)*scatter,y+(random()-.5)*scatter,size,size);
      }
    }
    ctx.globalAlpha=1;
    if (!secondary) {
      for(let i=0;i<2400;i++) {
        const t = random()*tau;
        const r = 275 + pow(random(),2)*136;
        const size = .65+random()*2.4;
        ctx.globalAlpha = random()*.87*(1-(r-275)/145);
        ctx.fillRect(cos(t)*r,sin(t)*r,size,size);
      }
    }
  }

  drawPlasma('plasma',false);
  drawPlasma('veil',true);
  drawSky();
  let redraw;
  window.addEventListener('resize', () => {
    clearTimeout(redraw);
    redraw=setTimeout(drawSky,120);
  });
  new ResizeObserver(() => {
    if (art.clientHeight) drawSky();
  }).observe(art);
  function tint(value) {
    aura.style.setProperty('--hue',value+'deg');
    sky.style.filter = value === '0' ? '' : 'hue-rotate('+value+'deg)';
    document.querySelectorAll('[data-hue]').forEach(btn => btn.setAttribute('aria-pressed',btn.dataset.hue===value));
    localStorage.setItem('aura-hue',value);
  }
  const motion = document.getElementById('motion');
  function setMotion(enabled) {
    motion.setAttribute('aria-pressed', enabled);
    document.body.classList.toggle('paused',!enabled);
  }
  setMotion(localStorage.getItem('aura-motion') === null ? !matchMedia('(prefers-reduced-motion: reduce)').matches :
    localStorage.getItem('aura-motion')==='true');
  motion.onclick = () => {
    setMotion(document.body.classList.contains('paused'));
    localStorage.setItem('aura-motion',motion.getAttribute('aria-pressed'));
  };
  document.querySelectorAll('[data-hue]').forEach(btn => btn.onclick = () => tint(btn.dataset.hue));
  tint(localStorage.getItem('aura-hue') || '0');
  aura.onclick = () => {
    if (document.body.classList.contains('paused')) return;
    art.animate([{transform:'scale(1)'},{transform:'scale(.92)'},{transform:'scale(1.12)'},{transform:'scale(1)'}],
      {duration:940,easing:'ease-in-out'});
  };
})();
