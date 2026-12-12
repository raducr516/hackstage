// Generator QR standard ISO/IEC 18004 în TypeScript pur (fără dependențe externe).
// Mod Byte (UTF-8), nivel corecție erori M (~15%), versiuni 1–7 (până la 122 octeți).

export interface QrMatrix {
  version: number;
  size: number;
  mask: number;
  /** Matrice booleană size×size (`true` = modul negru, `false` = modul alb). */
  modules: boolean[][];
}

interface VersionSpec {
  version: number;
  size: number;
  dataCodewords: number;
  ecPerBlock: number;
  blocks: number;
  alignCenters: number[];
}

// ISO/IEC 18004, nivel corecție erori M, versiuni 1–7.
const VERSIONS_M: VersionSpec[] = [
  { version: 1, size: 21, dataCodewords: 16, ecPerBlock: 10, blocks: 1, alignCenters: [] },
  { version: 2, size: 25, dataCodewords: 28, ecPerBlock: 16, blocks: 1, alignCenters: [6, 18] },
  { version: 3, size: 29, dataCodewords: 44, ecPerBlock: 26, blocks: 1, alignCenters: [6, 22] },
  { version: 4, size: 33, dataCodewords: 64, ecPerBlock: 18, blocks: 2, alignCenters: [6, 26] },
  { version: 5, size: 37, dataCodewords: 86, ecPerBlock: 24, blocks: 2, alignCenters: [6, 30] },
  { version: 6, size: 41, dataCodewords: 108, ecPerBlock: 16, blocks: 4, alignCenters: [6, 34] },
  { version: 7, size: 45, dataCodewords: 124, ecPerBlock: 18, blocks: 4, alignCenters: [6, 22, 38] },
];

// Aritmetică în GF(256) cu polinomul primitiv x^8 + x^4 + x^3 + x^2 + 1 (0x11d).
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
})();

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(degree: number): Uint8Array {
  let poly = new Uint8Array([1]);
  for (let i = 0; i < degree; i++) {
    const next = new Uint8Array(poly.length + 1);
    const factor = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], factor);
    }
    poly = next;
  }
  return poly;
}

function rsComputeEcc(data: Uint8Array, ecCount: number): Uint8Array {
  const gen = rsGeneratorPoly(ecCount);
  const rem = new Uint8Array(ecCount);
  for (let i = 0; i < data.length; i++) {
    const factor = data[i] ^ rem[0];
    rem.copyWithin(0, 1);
    rem[ecCount - 1] = 0;
    if (factor !== 0) {
      for (let j = 0; j < ecCount; j++) {
        rem[j] ^= gfMul(gen[j + 1], factor);
      }
    }
  }
  return rem;
}

function encodeDataCodewords(bytes: Uint8Array, spec: VersionSpec, useEciUtf8: boolean): Uint8Array {
  const bits: number[] = [];
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
  };

  if (useEciUtf8) {
    // Indicator ECI = 0111 (4 biți) + ECI 26 = UTF-8 (00011010, 8 biți).
    pushBits(0b0111, 4);
    pushBits(26, 8);
  }
  // Indicator mod Byte = 0100 (4 biți), lungime pe 8 biți (versiuni 1–9).
  pushBits(0b0100, 4);
  pushBits(bytes.length, 8);
  for (let i = 0; i < bytes.length; i++) pushBits(bytes[i], 8);

  const capacityBits = spec.dataCodewords * 8;
  // Terminator: cel mult 4 zerouri.
  const termLen = Math.min(4, capacityBits - bits.length);
  pushBits(0, termLen);
  // Aliniere la octet.
  while (bits.length % 8 !== 0) bits.push(0);

  const out = new Uint8Array(spec.dataCodewords);
  const byteCount = bits.length / 8;
  for (let i = 0; i < byteCount; i++) {
    let v = 0;
    for (let b = 0; b < 8; b++) v = (v << 1) | bits[i * 8 + b];
    out[i] = v;
  }
  // Octeți de umplere alternanți 0xEC, 0x11.
  let padToggle = 0;
  for (let i = byteCount; i < spec.dataCodewords; i++) {
    out[i] = padToggle === 0 ? 0xec : 0x11;
    padToggle ^= 1;
  }
  return out;
}

function interleaveBlocks(data: Uint8Array, spec: VersionSpec): Uint8Array {
  const blockLen = spec.dataCodewords / spec.blocks;
  const dataBlocks: Uint8Array[] = [];
  const ecBlocks: Uint8Array[] = [];
  for (let b = 0; b < spec.blocks; b++) {
    const slice = data.subarray(b * blockLen, (b + 1) * blockLen);
    dataBlocks.push(slice);
    ecBlocks.push(rsComputeEcc(slice, spec.ecPerBlock));
  }
  const total = spec.dataCodewords + spec.blocks * spec.ecPerBlock;
  const result = new Uint8Array(total);
  let pos = 0;
  for (let i = 0; i < blockLen; i++) {
    for (let b = 0; b < spec.blocks; b++) result[pos++] = dataBlocks[b][i];
  }
  for (let i = 0; i < spec.ecPerBlock; i++) {
    for (let b = 0; b < spec.blocks; b++) result[pos++] = ecBlocks[b][i];
  }
  return result;
}

function formatBitsM(mask: number): number {
  // Nivel M = 00; date 5 biți = (0b00 << 3) | mask.
  const data = mask & 0b111;
  let rem = data << 10;
  for (let i = 4; i >= 0; i--) {
    if ((rem >>> (i + 10)) & 1) rem ^= 0x537 << i;
  }
  return ((data << 10) | rem) ^ 0x5412;
}

function versionBits(version: number): number {
  let rem = version << 12;
  for (let i = 5; i >= 0; i--) {
    if ((rem >>> (i + 12)) & 1) rem ^= 0x1f25 << i;
  }
  return (version << 12) | rem;
}

function maskCondition(mask: number, r: number, c: number): boolean {
  switch (mask) {
    case 0: return (r + c) % 2 === 0;
    case 1: return r % 2 === 0;
    case 2: return c % 3 === 0;
    case 3: return (r + c) % 3 === 0;
    case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    case 7: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
    default: return false;
  }
}

function drawFunctionPatterns(spec: VersionSpec): { modules: boolean[][]; isFunc: boolean[][] } {
  const n = spec.size;
  const modules: boolean[][] = Array.from({ length: n }, () => new Array<boolean>(n).fill(false));
  const isFunc: boolean[][] = Array.from({ length: n }, () => new Array<boolean>(n).fill(false));

  const setFunc = (r: number, c: number, dark: boolean) => {
    if (r < 0 || r >= n || c < 0 || c >= n) return;
    modules[r][c] = dark;
    isFunc[r][c] = true;
  };

  // Finder patterns (7×7) + separator alb de 1 modul.
  const drawFinder = (top: number, left: number) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = top + dr;
        const c = left + dc;
        if (r < 0 || r >= n || c < 0 || c >= n) continue;
        const dist = Math.max(Math.abs(dr - 3), Math.abs(dc - 3));
        const dark = dist !== 2 && dist !== 4;
        setFunc(r, c, dark);
      }
    }
  };
  drawFinder(0, 0);
  drawFinder(0, n - 7);
  drawFinder(n - 7, 0);

  // Timing patterns (rând 6, coloană 6).
  for (let i = 8; i < n - 8; i++) {
    setFunc(6, i, i % 2 === 0);
    setFunc(i, 6, i % 2 === 0);
  }

  // Alignment patterns (5×5).
  const centers = spec.alignCenters;
  for (const cr of centers) {
    for (const cc of centers) {
      // Nu suprapune peste cei 3 finderi.
      if ((cr === 6 && cc === 6) || (cr === 6 && cc === n - 7) || (cr === n - 7 && cc === 6)) continue;
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const dist = Math.max(Math.abs(dr), Math.abs(dc));
          setFunc(cr + dr, cc + dc, dist !== 1);
        }
      }
    }
  }

  // Rezervă zonele de format info + dark module.
  for (let i = 0; i <= 8; i++) {
    if (i !== 6) {
      setFunc(8, i, false);
      setFunc(i, 8, false);
    }
  }
  for (let i = 0; i < 8; i++) {
    setFunc(8, n - 1 - i, false);
    setFunc(n - 1 - i, 8, false);
  }
  // Dark module fix la (4*version + 9, 8).
  setFunc(n - 8, 8, true);

  // Version info (doar versiune ≥ 7).
  if (spec.version >= 7) {
    const bits = versionBits(spec.version);
    for (let i = 0; i < 18; i++) {
      const dark = ((bits >>> i) & 1) === 1;
      const a = n - 11 + (i % 3);
      const b = Math.floor(i / 3);
      setFunc(b, a, dark);
      setFunc(a, b, dark);
    }
  }

  return { modules, isFunc };
}

function drawFormatBits(modules: boolean[][], mask: number): void {
  const n = modules.length;
  const bits = formatBitsM(mask);
  const bit = (i: number) => ((bits >>> i) & 1) === 1;

  // Copia 1: în jurul finderului stânga-sus (bit 14 -> bit 0).
  for (let i = 0; i <= 5; i++) modules[8][i] = bit(14 - i);
  modules[8][7] = bit(8);
  modules[8][8] = bit(7);
  modules[7][8] = bit(6);
  for (let i = 0; i <= 5; i++) modules[5 - i][8] = bit(5 - i);

  // Copia 2: stânga-jos (biți 14..8) și dreapta-sus (biți 7..0).
  for (let i = 0; i < 7; i++) modules[n - 1 - i][8] = bit(14 - i);
  for (let i = 0; i < 8; i++) modules[8][n - 8 + i] = bit(7 - i);
}

function penaltyScore(modules: boolean[][]): number {
  const n = modules.length;
  let score = 0;

  // Regula 1: ≥ 5 module identice consecutive pe rând sau coloană.
  for (let r = 0; r < n; r++) {
    let runColor = modules[r][0];
    let runLen = 1;
    for (let c = 1; c < n; c++) {
      if (modules[r][c] === runColor) {
        runLen++;
      } else {
        if (runLen >= 5) score += 3 + (runLen - 5);
        runColor = modules[r][c];
        runLen = 1;
      }
    }
    if (runLen >= 5) score += 3 + (runLen - 5);
  }
  for (let c = 0; c < n; c++) {
    let runColor = modules[0][c];
    let runLen = 1;
    for (let r = 1; r < n; r++) {
      if (modules[r][c] === runColor) {
        runLen++;
      } else {
        if (runLen >= 5) score += 3 + (runLen - 5);
        runColor = modules[r][c];
        runLen = 1;
      }
    }
    if (runLen >= 5) score += 3 + (runLen - 5);
  }

  // Regula 2: blocuri 2×2 de aceeași culoare.
  for (let r = 0; r < n - 1; r++) {
    for (let c = 0; c < n - 1; c++) {
      const color = modules[r][c];
      if (color === modules[r][c + 1] && color === modules[r + 1][c] && color === modules[r + 1][c + 1]) {
        score += 3;
      }
    }
  }

  // Regula 3: tipar asemănător finderului (1:1:3:1:1 cu 4 albe înainte sau după).
  const finderLike = (arr: boolean[]): number => {
    let hits = 0;
    for (let i = 0; i <= arr.length - 11; i++) {
      const a =
        arr[i] && !arr[i + 1] && arr[i + 2] && arr[i + 3] && arr[i + 4] && !arr[i + 5] && arr[i + 6] &&
        !arr[i + 7] && !arr[i + 8] && !arr[i + 9] && !arr[i + 10];
      const b =
        !arr[i] && !arr[i + 1] && !arr[i + 2] && !arr[i + 3] &&
        arr[i + 4] && !arr[i + 5] && arr[i + 6] && arr[i + 7] && arr[i + 8] && !arr[i + 9] && arr[i + 10];
      if (a || b) hits++;
    }
    return hits * 40;
  };
  for (let r = 0; r < n; r++) score += finderLike(modules[r]);
  for (let c = 0; c < n; c++) {
    const col: boolean[] = [];
    for (let r = 0; r < n; r++) col.push(modules[r][c]);
    score += finderLike(col);
  }

  // Regula 4: proporția modulelor negre față de 50%.
  let dark = 0;
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) if (modules[r][c]) dark++;
  }
  const pct = (dark * 100) / (n * n);
  const k = Math.floor(Math.abs(pct - 50) / 5);
  score += k * 10;

  return score;
}

/** Generează matricea QR ISO/IEC 18004 (mod Byte, ECI 26 UTF-8 pentru non-ASCII, corecție M, versiuni 1–7). */
export function generateQr(text: string): QrMatrix {
  const bytes = new TextEncoder().encode(text);
  const useEciUtf8 = bytes.some((b) => b >= 0x80);
  // 4 biți mod + 8 biți lungime (+ 12 biți ECI 26 dacă există octeți non-ASCII).
  const headerBits = (useEciUtf8 ? 12 : 0) + 12;
  const neededBits = headerBits + bytes.length * 8;
  const maxSpec = VERSIONS_M[VERSIONS_M.length - 1];
  const maxBytes = Math.floor((maxSpec.dataCodewords * 8 - headerBits) / 8);
  const spec = VERSIONS_M.find((v) => neededBits <= v.dataCodewords * 8);
  if (!spec) {
    throw new Error(`Adresa este prea lungă pentru codul QR (${bytes.length} octeți, maxim ${maxBytes}).`);
  }

  const data = encodeDataCodewords(bytes, spec, useEciUtf8);
  const codewords = interleaveBlocks(data, spec);
  const { modules: base, isFunc } = drawFunctionPatterns(spec);

  // Plasare biți în zig-zag dreapta -> stânga, sărind coloana 6.
  const n = spec.size;
  let bitIndex = 0;
  const totalBits = codewords.length * 8;
  let upward = true;
  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let step = 0; step < n; step++) {
      const r = upward ? n - 1 - step : step;
      for (let dx = 0; dx < 2; dx++) {
        const c = right - dx;
        if (isFunc[r][c]) continue;
        let dark = false;
        if (bitIndex < totalBits) {
          const byte = codewords[bitIndex >>> 3];
          dark = ((byte >>> (7 - (bitIndex & 7))) & 1) === 1;
          bitIndex++;
        }
        base[r][c] = dark;
      }
    }
    upward = !upward;
  }

  // Alege masca cu penalizarea cea mai mică (0..7).
  let bestMask = 0;
  let bestScore = Infinity;
  let bestModules: boolean[][] = base;

  for (let mask = 0; mask < 8; mask++) {
    const candidate = base.map((row, r) =>
      row.map((val, c) => (isFunc[r][c] ? val : maskCondition(mask, r, c) ? !val : val)),
    );
    drawFormatBits(candidate, mask);
    const sc = penaltyScore(candidate);
    if (sc < bestScore) {
      bestScore = sc;
      bestMask = mask;
      bestModules = candidate;
    }
  }

  return { version: spec.version, size: n, mask: bestMask, modules: bestModules };
}

/** Construiește path-ul SVG unic pentru modulele negre (cu quiet zone de `quiet` module). */
export function qrSvgPath(qr: QrMatrix, quiet = 4): { viewBox: string; path: string; totalSize: number } {
  const parts: string[] = [];
  for (let r = 0; r < qr.size; r++) {
    const row = qr.modules[r];
    let c = 0;
    while (c < qr.size) {
      if (!row[c]) { c++; continue; }
      const start = c;
      while (c < qr.size && row[c]) c++;
      const w = c - start;
      parts.push(`M${start + quiet},${r + quiet}h${w}v1h-${w}z`);
    }
  }
  const totalSize = qr.size + quiet * 2;
  return { viewBox: `0 0 ${totalSize} ${totalSize}`, path: parts.join(""), totalSize };
}

if (import.meta.env.DEV && typeof window !== "undefined") {
  (window as unknown as {
    __greffierQr?: { generateQr: typeof generateQr; qrSvgPath: typeof qrSvgPath };
  }).__greffierQr = { generateQr, qrSvgPath };
}
