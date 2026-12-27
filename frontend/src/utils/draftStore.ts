/**
 * Persistent draft storage for interrupted road damage submissions.
 *
 * Keeps the exact `clientUuid` (`Idempotency-Key`), form fields, GPS metadata,
 * and captured photo blobs in IndexedDB so citizens can safely retry after a
 * network drop without ever creating duplicate reports.
 */

export interface PendingReportDraft {
  clientUuid: string;
  description: string;
  damageType: string;
  severity: string;
  jurisdictionId: string;
  address: string;
  latitude: string;
  longitude: string;
  gpsAccuracyM: number | null;
  locationSource: "gps" | "manual";
  capturedAt: string | null;
  contextPhoto: File | null;
  detailPhoto: File | null;
  savedAt: string;
}

const DB_NAME = "pavexa_citizen_drafts";
const STORE_NAME = "drafts";
const DRAFT_KEY = "pending_report";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function savePendingDraft(draft: PendingReportDraft): Promise<void> {
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readwrite");
      tx.objectStore(STORE_NAME).put(draft, DRAFT_KEY);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {
    // Fallback metadata-only notice if IndexedDB is blocked in private mode.
    try {
      sessionStorage.setItem(
        DRAFT_KEY,
        JSON.stringify({ ...draft, contextPhoto: null, detailPhoto: null }),
      );
    } catch {
      // Ignore storage quota errors gracefully.
    }
  }
}

export async function loadPendingDraft(): Promise<PendingReportDraft | null> {
  try {
    const db = await openDb();
    const record = await new Promise<PendingReportDraft | undefined>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readonly");
      const req = tx.objectStore(STORE_NAME).get(DRAFT_KEY);
      req.onsuccess = () => resolve(req.result as PendingReportDraft | undefined);
      req.onerror = () => reject(req.error);
    });
    db.close();
    if (record) return record;
  } catch {
    // Fall through to sessionStorage fallback.
  }
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY);
    if (raw) return JSON.parse(raw) as PendingReportDraft;
  } catch {
    return null;
  }
  return null;
}

export async function clearPendingDraft(): Promise<void> {
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, "readwrite");
      tx.objectStore(STORE_NAME).delete(DRAFT_KEY);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  } catch {
    // Ignore errors during cleanup.
  }
  try {
    sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // Ignore errors during cleanup.
  }
}
