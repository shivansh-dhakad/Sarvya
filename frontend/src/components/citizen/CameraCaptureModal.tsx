import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "../../i18n/I18nContext";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { CameraIcon, ShieldIcon, WarningIcon, XCircleIcon } from "../Icons";

interface CameraCaptureModalProps {
  open: boolean;
  slotLabel: string;
  onClose: () => void;
  onCapture: (file: File) => void;
  onFallbackUpload: () => void;
}

export function CameraCaptureModal({
  open,
  slotLabel,
  onClose,
  onCapture,
  onFallbackUpload,
}: CameraCaptureModalProps) {
  const { dict } = useTranslation();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [status, setStatus] = useState<"idle" | "requesting" | "ready" | "denied">("idle");
  const [capturing, setCapturing] = useState(false);

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!open) {
      stopStream();
      setStatus("idle");
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("denied");
      return;
    }

    let cancelled = false;
    setStatus("requesting");
    navigator.mediaDevices
      .getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      })
      .then((stream) => {
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          void videoRef.current.play();
        }
        setStatus("ready");
      })
      .catch(() => {
        if (!cancelled) setStatus("denied");
      });

    return () => {
      cancelled = true;
      stopStream();
    };
  }, [open, stopStream]);

  if (!open) return null;

  const handleSnap = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0 || video.videoHeight === 0) return;
    setCapturing(true);
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      setCapturing(false);
      return;
    }
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        setCapturing(false);
        if (!blob) return;
        const file = new File([blob], `road-${Date.now()}.jpg`, { type: "image/jpeg" });
        stopStream();
        onCapture(file);
        onClose();
      },
      "image/jpeg",
      0.9,
    );
  };

  return (
    <div
      className="fixed inset-0 z-50 flex flex-col bg-white"
      role="dialog"
      aria-modal="true"
      aria-label={slotLabel}
    >
      {/* Top bar */}
      <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">{slotLabel}</p>
          <p className="text-sm font-medium text-slate-900">{dict.reportForm.framingDistance}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="inline-flex h-11 w-11 items-center justify-center rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
          aria-label={dict.reportForm.cameraClose}
        >
          <XCircleIcon className="h-5 w-5" />
        </button>
      </div>

      {/* Camera viewport */}
      <div className="relative flex flex-1 items-center justify-center overflow-hidden bg-slate-900">
        {status === "denied" ? (
          <div className="mx-4 max-w-md space-y-4 rounded-xl border border-slate-200 bg-white p-6 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-amber-50 text-amber-700">
              <WarningIcon className="h-6 w-6" />
            </div>
            <h2 className="text-base font-semibold text-slate-900">{dict.reportForm.cameraPermissionTitle}</h2>
            <p className="text-sm text-slate-600">{dict.reportForm.cameraDenied}</p>
            <div className="flex flex-col gap-2 pt-2">
              <Button
                fullWidth
                size="lg"
                onClick={() => {
                  onClose();
                  onFallbackUpload();
                }}
              >
                {dict.reportForm.uploadGallery}
              </Button>
              <Button fullWidth variant="secondary" size="md" onClick={onClose}>
                {dict.common.cancel}
              </Button>
            </div>
          </div>
        ) : (
          <>
            <video
              ref={videoRef}
              playsInline
              muted
              autoPlay
              className="h-full w-full object-cover"
            />
            {/* Framing overlay: visual guide only */}
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center p-6">
              <div className="relative h-56 w-full max-w-md rounded-xl border-2 border-dashed border-white/90 sm:h-72">
                <span className="absolute -left-0.5 -top-0.5 h-6 w-6 rounded-tl-xl border-l-4 border-t-4 border-white" />
                <span className="absolute -right-0.5 -top-0.5 h-6 w-6 rounded-tr-xl border-r-4 border-t-4 border-white" />
                <span className="absolute -bottom-0.5 -left-0.5 h-6 w-6 rounded-bl-xl border-b-4 border-l-4 border-white" />
                <span className="absolute -bottom-0.5 -right-0.5 h-6 w-6 rounded-br-xl border-b-4 border-r-4 border-white" />
                <div className="absolute inset-x-0 bottom-3 flex justify-center px-3">
                  <span className="rounded-md bg-slate-900/75 px-3 py-1 text-center text-xs font-medium text-white">
                    {dict.reportForm.cameraOverlayLabel}
                  </span>
                </div>
              </div>
              <p className="mt-3 max-w-md rounded-md bg-slate-900/75 px-3 py-1.5 text-center text-xs text-white">
                {dict.reportForm.tipNoTraffic} · {dict.reportForm.framingDisclaimer}
              </p>
            </div>
            {status === "requesting" && (
              <div className="absolute inset-0 flex items-center justify-center bg-slate-900/60">
                <p className="rounded-lg bg-white px-4 py-2 text-sm font-medium text-slate-900">
                  {dict.reportForm.cameraPermissionTitle}…
                </p>
              </div>
            )}
          </>
        )}
      </div>

      {/* Bottom shutter controls */}
      {status !== "denied" && (
        <div className="border-t border-slate-200 bg-white px-4 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-3">
          <div className="mx-auto flex max-w-md flex-col gap-3">
            <Alert tone="info">
              <div className="flex items-start gap-2 text-xs">
                <ShieldIcon className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{dict.reportForm.tipFullDamage} {dict.reportForm.tipSurroundingRoad}</span>
              </div>
            </Alert>
            <div className="flex items-center gap-3">
              <Button
                variant="secondary"
                size="lg"
                onClick={() => {
                  onClose();
                  onFallbackUpload();
                }}
              >
                {dict.reportForm.uploadGallery}
              </Button>
              <Button
                fullWidth
                size="lg"
                disabled={status !== "ready" || capturing}
                loading={capturing}
                onClick={handleSnap}
              >
                <CameraIcon className="h-5 w-5" />
                {dict.reportForm.cameraSwitch}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
