export interface ImageQualityIssue {
  code: "blur" | "dark" | "bright" | "low_res" | "edge_crop";
  severity: "warning" | "suggestion";
  width?: number;
  height?: number;
  metric: number;
}

export interface ImageQualityReport {
  width: number;
  height: number;
  brightness: number;
  laplacianVariance: number;
  issues: ImageQualityIssue[];
  ok: boolean;
}

const MAX_ANALYSIS_SIDE = 320;

export async function analyzeImageQuality(file: File): Promise<ImageQualityReport> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Could not decode image."));
      el.src = url;
    });

    const width = img.naturalWidth;
    const height = img.naturalHeight;
    const scale = Math.min(1, MAX_ANALYSIS_SIDE / Math.max(width, height));
    const sw = Math.max(16, Math.round(width * scale));
    const sh = Math.max(16, Math.round(height * scale));

    const canvas = document.createElement("canvas");
    canvas.width = sw;
    canvas.height = sh;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return { width, height, brightness: 128, laplacianVariance: 100, issues: [], ok: true };
    }
    ctx.drawImage(img, 0, 0, sw, sh);
    const { data } = ctx.getImageData(0, 0, sw, sh);

    const gray = new Float32Array(sw * sh);
    let brightnessSum = 0;
    for (let i = 0; i < sw * sh; i++) {
      const r = data[i * 4];
      const g = data[i * 4 + 1];
      const b = data[i * 4 + 2];
      const lum = 0.299 * r + 0.587 * g + 0.114 * b;
      gray[i] = lum;
      brightnessSum += lum;
    }
    const brightness = brightnessSum / (sw * sh);

    // Compute discrete Laplacian variance for blur estimation.
    let lapSum = 0;
    let lapSqSum = 0;
    let lapCount = 0;
    let borderEnergy = 0;
    let borderCount = 0;

    for (let y = 1; y < sh - 1; y++) {
      for (let x = 1; x < sw - 1; x++) {
        const idx = y * sw + x;
        const lap =
          gray[idx - sw] +
          gray[idx + sw] +
          gray[idx - 1] +
          gray[idx + 1] -
          4 * gray[idx];
        lapSum += lap;
        lapSqSum += lap * lap;
        lapCount++;

        const nearBorder = x <= 6 || x >= sw - 7 || y <= 6 || y >= sh - 7;
        if (nearBorder) {
          borderEnergy += Math.abs(lap);
          borderCount++;
        }
      }
    }

    const lapMean = lapCount > 0 ? lapSum / lapCount : 0;
    const laplacianVariance = lapCount > 0 ? lapSqSum / lapCount - lapMean * lapMean : 0;
    const borderAvg = borderCount > 0 ? borderEnergy / borderCount : 0;
    const interiorAvg = lapCount > 0 ? Math.sqrt(Math.max(0, laplacianVariance)) : 1;

    const issues: ImageQualityIssue[] = [];
    const shortSide = Math.min(width, height);
    if (shortSide < 320) {
      issues.push({ code: "low_res", severity: "warning", width, height, metric: shortSide });
    }
    if (laplacianVariance < 55) {
      issues.push({ code: "blur", severity: "warning", metric: Math.round(laplacianVariance) });
    }
    if (brightness < 45) {
      issues.push({ code: "dark", severity: "warning", metric: Math.round(brightness) });
    } else if (brightness > 225) {
      issues.push({ code: "bright", severity: "warning", metric: Math.round(brightness) });
    }
    // Advisory only — never blocks or rejects reports solely for large-area damage.
    if (borderAvg > Math.max(24, interiorAvg * 1.65)) {
      issues.push({ code: "edge_crop", severity: "suggestion", metric: Math.round(borderAvg) });
    }

    return {
      width,
      height,
      brightness: Math.round(brightness),
      laplacianVariance: Math.round(laplacianVariance),
      issues,
      ok: issues.filter((item) => item.severity === "warning").length === 0,
    };
  } finally {
    URL.revokeObjectURL(url);
  }
}
