/**
 * Minimal EXIF GPS reader for JPEG uploads.
 *
 * Only reads the GPS latitude/longitude from the APP1 segment so the report form
 * can auto-fill the location when the device geolocation is unavailable.
 */

export interface ExifGps {
  latitude: number;
  longitude: number;
}

const TAG_GPS_INFO = 0x8825;
const GPS_LAT_REF = 0x0001;
const GPS_LAT = 0x0002;
const GPS_LNG_REF = 0x0003;
const GPS_LNG = 0x0004;
const MAX_EXIF_BYTES = 256 * 1024;

function readRational(view: DataView, offset: number, little: boolean): number {
  if (offset + 8 > view.byteLength) return NaN;
  const num = view.getUint32(offset, little);
  const den = view.getUint32(offset + 4, little);
  return den === 0 ? NaN : num / den;
}

function readDms(view: DataView, offset: number, little: boolean): number {
  const d = readRational(view, offset, little);
  const m = readRational(view, offset + 8, little);
  const s = readRational(view, offset + 16, little);
  return d + m / 60 + s / 3600;
}

function findGpsIfd(view: DataView, tiffOffset: number, ifdOffset: number, little: boolean): number | null {
  if (ifdOffset + 2 > view.byteLength) return null;
  const count = view.getUint16(ifdOffset, little);
  for (let i = 0; i < count; i++) {
    const entry = ifdOffset + 2 + i * 12;
    if (entry + 12 > view.byteLength) break;
    if (view.getUint16(entry, little) === TAG_GPS_INFO) {
      return view.getUint32(entry + 8, little);
    }
  }
  return null;
}

function parseTiff(view: DataView, tiffOffset: number): ExifGps | null {
  if (tiffOffset + 8 > view.byteLength) return null;
  const byteOrder = view.getUint16(tiffOffset, false);
  if (byteOrder !== 0x4949 && byteOrder !== 0x4d4d) return null;
  const little = byteOrder === 0x4949;
  if (view.getUint16(tiffOffset + 2, little) !== 0x002a) return null;

  const ifd0Rel = view.getUint32(tiffOffset + 4, little);
  const gpsRel = findGpsIfd(view, tiffOffset, tiffOffset + ifd0Rel, little);
  if (gpsRel === null) return null;
  const gpsIfd = tiffOffset + gpsRel;
  if (gpsIfd + 2 > view.byteLength) return null;

  const count = view.getUint16(gpsIfd, little);
  let latRef = "N";
  let lngRef = "E";
  let lat: number | null = null;
  let lng: number | null = null;

  for (let i = 0; i < count; i++) {
    const entry = gpsIfd + 2 + i * 12;
    if (entry + 12 > view.byteLength) break;
    const tag = view.getUint16(entry, little);
    const valueOffset = tiffOffset + view.getUint32(entry + 8, little);
    if (tag === GPS_LAT_REF) {
      latRef = String.fromCharCode(view.getUint8(entry + 8));
    } else if (tag === GPS_LNG_REF) {
      lngRef = String.fromCharCode(view.getUint8(entry + 8));
    } else if (tag === GPS_LAT) {
      lat = readDms(view, valueOffset, little);
    } else if (tag === GPS_LNG) {
      lng = readDms(view, valueOffset, little);
    }
  }

  if (lat === null || lng === null || Number.isNaN(lat) || Number.isNaN(lng)) return null;
  if (latRef.toUpperCase() === "S") lat = -lat;
  if (lngRef.toUpperCase() === "W") lng = -lng;
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return null;
  return { latitude: lat, longitude: lng };
}

export async function readExifGps(file: File): Promise<ExifGps | null> {
  try {
    if (!/jpe?g/i.test(file.type) && !/\.jpe?g$/i.test(file.name)) return null;
    const buffer = await file.slice(0, MAX_EXIF_BYTES).arrayBuffer();
    const view = new DataView(buffer);
    if (view.byteLength < 4 || view.getUint16(0) !== 0xffd8) return null;

    let offset = 2;
    while (offset + 4 <= view.byteLength) {
      if (view.getUint8(offset) !== 0xff) break;
      const marker = view.getUint8(offset + 1);
      if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) {
        offset += 2;
        continue;
      }
      if (marker === 0xda || marker === 0xd9) break;
      const size = view.getUint16(offset + 2);
      if (size < 2) break;
      const segmentStart = offset + 4;
      const segmentEnd = offset + 2 + size;
      if (marker === 0xe1 && segmentEnd <= view.byteLength && segmentEnd - segmentStart >= 6) {
        const isExif =
          view.getUint32(segmentStart) === 0x45786966 && view.getUint16(segmentStart + 4) === 0;
        if (isExif) return parseTiff(view, segmentStart + 6);
      }
      offset = segmentEnd;
    }
  } catch {
    // Unreadable or malformed image metadata: no EXIF location available.
  }
  return null;
}
