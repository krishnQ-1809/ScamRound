// เอฟเฟกต์ภาพซ่าแบบทีวีเก่า: วาดภาพ .photo ใหม่ด้วย WebGL ทับตำแหน่งเดิม
// ตำแหน่งภาพอ่านจาก CSS ถ้าเครื่องไม่มี WebGL จะเห็นภาพนิ่งปกติ
const VERTEX = "attribute vec2 a; void main() { gl_Position = vec4(a, 0.0, 1.0); }";
const FRAGMENT = `
precision highp float;
uniform sampler2D image;
uniform vec2 size;    // ขนาดจอ (หน่วย px ของ CSS)
uniform float scale;  // px จริงต่อ 1 px ของ CSS
uniform vec4 rect;    // ภาพอยู่ตรงไหน: x, y, กว้าง, สูง
uniform float frame;  // เลขเฟรม ใช้สุ่ม
uniform float time;
uniform float burst;  // ความแรงของจังหวะภาพฉีก 0 ถึง 1
uniform float seed;   // เปลี่ยนทุกครั้งที่ภาพฉีก
uniform float cutout; // 1 = กำลังวาดชั้นฮู้ด

float hash(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}

vec4 photo(vec2 p) {
  vec2 uv = (p - rect.xy) / rect.zw;
  if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) return vec4(0.0);
  vec4 c = texture2D(image, uv);
  if (cutout < 0.5) {
    // ภาพที่ไม่ชิดขอบจอ ให้ขอบนั้นค่อยๆ จมหายไปในสีพื้น
    c *= mix(1.0, smoothstep(0.0, 0.3, uv.x), clamp(rect.x / 60.0, 0.0, 1.0));
    c *= mix(1.0, smoothstep(0.0, 0.25, uv.y), clamp(rect.y / 60.0, 0.0, 1.0));
  }
  return c;
}

void main() {
  vec2 p = vec2(gl_FragCoord.x, size.y * scale - gl_FragCoord.y) / scale;

  // แถบสัญญาณรบกวนที่ไหลลงช้าๆ
  float roll = fract(time * 0.17) * 1.3 - 0.15;
  float band = smoothstep(0.07, 0.0, abs(p.y / size.y - roll));

  float small = clamp(max(size.x, size.y) / 1300.0, 0.5, 1.3); // จอเล็กเหลื่อมน้อยลงตามส่วน
  float line = floor(p.y / 2.0);
  float shift = (hash(vec2(line, frame)) - 0.5) * (1.2 + (band * 16.0 + burst * 10.0) * small);

  // ขยับตลอดเวลา: ภาพส่ายเบาๆ และมีท่อนเล็กๆ เลื่อนสลับที่ 8 ครั้งต่อวินาที
  if (time > 0.0) {
    shift += sin(p.y * 0.018 + time * 3.1) * 1.6 + sin(p.y * 0.07 - time * 7.3) * 0.8;
    float tick = floor(time * 8.0);
    float slice = floor(p.y / size.y * 26.0);
    if (hash(vec2(slice, tick)) > 0.86) shift += (hash(vec2(slice, tick + 9.0)) - 0.5) * size.x * 0.045;
  }

  // ภาพฉีกแรงทั้งจอ เฉพาะจังหวะ burst
  float strip = floor(p.y / size.y * (9.0 + 16.0 * hash(vec2(seed, 7.0))));
  if (hash(vec2(strip, seed)) > 0.62) {
    shift += (hash(vec2(strip, seed + 3.0)) - 0.5) * size.x * 0.2 * burst;
  }

  vec2 q = vec2(p.x + shift, p.y);
  float split = 2.4 + 1.2 * sin(time * 2.3) + (band * 5.0 + burst * 12.0) * small;
  vec4 r = photo(q + vec2(split, 0.0));
  vec4 g = photo(q);
  vec4 b = photo(q - vec2(split, 0.0));
  float alpha = max(g.a, max(r.a, b.a));
  vec3 color = vec3(r.r, g.g, b.b);
  if (cutout < 0.5) {
    color += vec3(0.02, 0.031, 0.035) * (1.0 - alpha);
    alpha = 1.0;
  }

  // เม็ดซ่า และขีดขาวสั้นๆ
  float grain = hash(floor(p / vec2(2.0, 1.5)) + frame * 17.0);
  float dash = step(0.9975 - band * 0.02 - burst * 0.012, hash(vec2(floor(p.x / 14.0) + frame * 5.0, line)));
  float gain = 0.13 + band * 0.16 + burst * 0.12;
  color += (grain - 0.42) * gain * alpha;
  color += dash * (0.12 + 0.3 * grain) * alpha;
  color *= 0.86 + 0.14 * step(1.5, mod(p.y, 3.0));
  gl_FragColor = vec4(max(color, 0.0), alpha);
}`;

function compile(gl) {
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error("shader ใช้ไม่ได้");
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "a");
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  const found = {};
  return (name) => (found[name] ??= gl.getUniformLocation(program, name));
}

function upload(gl, image) {
  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
  for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
  return texture;
}

export async function glitch(root) {
  const images = [...root.querySelectorAll(".photo")];
  await Promise.all(images.map((image) => image.decode()));
  const surface = document.createElement("canvas");
  const gl = surface.getContext("webgl", { premultipliedAlpha: true });
  if (!gl || !root.isConnected) return;
  const at = compile(gl);
  const layers = images.map((image, index) => {
    const canvas = document.createElement("canvas");
    canvas.className = index ? "fx hood" : "fx";
    image.after(canvas);
    return { image, canvas, texture: upload(gl, image), cutout: index };
  });
  root.classList.add("live");

  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  let frame = 0, last = 0, seed = 1, from = 900, until = 1300;

  function draw(now) {
    if (!root.isConnected) return gl.getExtension("WEBGL_lose_context")?.loseContext();
    requestAnimationFrame(draw);
    if (now - last < 40) return; // ราว 20 ภาพต่อวินาที
    last = now;
    if (!calm.matches) frame = (frame + 1) % 997;
    if (now > until) {
      from = now + 700 + Math.random() * 1500;
      until = from + 220 + Math.random() * 320;
    }
    const burst = !calm.matches && now > from ? 0.45 + Math.random() * 0.55 : 0;
    if (burst && frame % 3 === 0) seed = Math.floor(Math.random() * 500);

    const box = root.getBoundingClientRect();
    if (!box.width || box.bottom <= 0) return; // หน้านี้ไม่ได้ใช้ภาพ หรือเลื่อนพ้นภาพไปแล้ว
    const scale = Math.min(devicePixelRatio || 1, 2, 1920 / Math.max(box.width, box.height));
    const width = Math.round(box.width * scale), height = Math.round(box.height * scale);
    if (surface.width !== width || surface.height !== height) {
      surface.width = width;
      surface.height = height;
      gl.viewport(0, 0, width, height);
    }
    gl.uniform2f(at("size"), box.width, height / scale);
    gl.uniform1f(at("scale"), scale);
    gl.uniform1f(at("frame"), frame);
    gl.uniform1f(at("time"), calm.matches ? 0 : (now / 1000) % 600);
    gl.uniform1f(at("burst"), burst);
    gl.uniform1f(at("seed"), seed);
    for (const { image, canvas, texture, cutout } of layers) {
      const place = image.getBoundingClientRect();
      if (!place.width) continue; // CSS ซ่อนชั้นนี้อยู่
      gl.uniform4f(at("rect"), place.x - box.x, place.y - box.y, place.width, place.height);
      gl.uniform1f(at("cutout"), cutout);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      const target = canvas.getContext("2d");
      target.clearRect(0, 0, width, height);
      target.drawImage(surface, 0, 0);
    }
  }
  requestAnimationFrame(draw);
  return () => {
    from = performance.now();
    until = from + 380;
  };
}
