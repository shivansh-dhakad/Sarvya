import { useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { CameraIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, CardBody, CardHeader } from "../../components/ui/Card";
import { Input, Select, Textarea } from "../../components/ui/Input";
import { useToast } from "../../hooks/useToast";
import { getApiErrorMessage } from "../../services/api";
import { jurisdictionsService } from "../../services/jurisdictions.service";
import { reportsService } from "../../services/reports.service";
import { DAMAGE_TYPE_OPTIONS, MAX_IMAGE_MB, MAX_REPORT_IMAGES, SEVERITY_LABELS } from "../../utils/constants";
import { formatBytes } from "../../utils/format";

interface FormErrors {
  description?: string;
  jurisdiction_id?: string;
  latitude?: string;
  longitude?: string;
  files?: string;
}

export function NewReportPage() {
  const navigate = useNavigate();
  const { success, error: toastError, info } = useToast();
  const clientUuid = useRef<string>(crypto.randomUUID()).current;

  const [jurisdictions, setJurisdictions] = useState<{ id: string; name: string; code: string }[]>([]);
  const [jurisdictionsError, setJurisdictionsError] = useState<string | null>(null);

  const [description, setDescription] = useState("");
  const [damageType, setDamageType] = useState("unknown");
  const [severity, setSeverity] = useState("");
  const [jurisdictionId, setJurisdictionId] = useState("");
  const [address, setAddress] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [errors, setErrors] = useState<FormErrors>({});
  const [locating, setLocating] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    jurisdictionsService
      .publicList()
      .then((items) => {
        if (!active) return;
        setJurisdictions(items);
        if (items.length === 1) setJurisdictionId(items[0].id);
      })
      .catch((err) => {
        if (active) setJurisdictionsError(getApiErrorMessage(err, "Could not load jurisdictions."));
      });
    return () => {
      active = false;
    };
  }, []);

  const remainingSlots = useMemo(() => MAX_REPORT_IMAGES - files.length, [files.length]);

  const useMyLocation = () => {
    if (!("geolocation" in navigator)) {
      toastError("This browser does not support location access. Enter the coordinates manually.");
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLatitude(position.coords.latitude.toFixed(6));
        setLongitude(position.coords.longitude.toFixed(6));
        setLocating(false);
        info("Location filled from your device.");
      },
      () => {
        setLocating(false);
        toastError("Could not read your location. Enter the coordinates manually.");
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const handleFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (selected.length === 0) return;
    const nextErrors: FormErrors = {};
    const accepted: File[] = [];
    for (const file of selected) {
      if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
        nextErrors.files = "Only JPEG, PNG and WebP images are accepted.";
        continue;
      }
      if (file.size > MAX_IMAGE_MB * 1024 * 1024) {
        nextErrors.files = `Each image must be smaller than ${MAX_IMAGE_MB} MB.`;
        continue;
      }
      accepted.push(file);
    }
    const combined = [...files, ...accepted].slice(0, MAX_REPORT_IMAGES);
    if (files.length + accepted.length > MAX_REPORT_IMAGES) {
      nextErrors.files = `You can attach at most ${MAX_REPORT_IMAGES} images.`;
    }
    setFiles(combined);
    setErrors((current) => ({ ...current, files: nextErrors.files }));
  };

  const removeFile = (index: number) => {
    setFiles((current) => current.filter((_, position) => position !== index));
  };

  const validate = (): boolean => {
    const next: FormErrors = {};
    if (description.trim().length < 5) next.description = "Describe the damage in at least 5 characters.";
    if (!jurisdictionId) next.jurisdiction_id = "Select the area where the damage is.";
    const lat = Number(latitude);
    const lng = Number(longitude);
    if (latitude === "" || Number.isNaN(lat) || lat < -90 || lat > 90) next.latitude = "Enter a latitude between -90 and 90.";
    if (longitude === "" || Number.isNaN(lng) || lng < -180 || lng > 180) next.longitude = "Enter a longitude between -180 and 180.";
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!validate()) return;
    setSubmitting(true);
    try {
      // Report + photos in one request. The server queues image analysis and returns at
      // once; the report page polls until the check is done.
      const report = await reportsService.createWithImages(
        {
          description: description.trim(),
          damage_type: damageType,
          severity_claim: severity || null,
          latitude: Number(latitude),
          longitude: Number(longitude),
          jurisdiction_id: jurisdictionId,
          address_text: address.trim() || undefined,
          client_uuid: clientUuid,
        },
        files,
      );
      success(files.length > 0 ? "Report submitted. Your photo is being checked." : "Report submitted. Thank you.");
      navigate(`/citizen/reports/${report.id}`, { replace: true });
    } catch (err) {
      toastError(getApiErrorMessage(err, "Could not submit the report."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <p className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">New report</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Report road damage</h1>
        <p className="mt-1 text-sm text-slate-500">
          Tell us what you see and where it is. The authority in your area will review it.
        </p>
      </div>

      {jurisdictionsError && <Alert tone="error">{jurisdictionsError}</Alert>}

      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        <Card>
          <CardHeader title="What is damaged?" />
          <CardBody className="space-y-4">
            <Textarea
              label="Description"
              placeholder="Example: Deep pothole in the left lane, about 60 cm wide, near the school gate."
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              error={errors.description}
              hint="Do not include personal information."
              maxLength={2000}
              required
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <Select label="Damage type" value={damageType} onChange={(event) => setDamageType(event.target.value)}>
                {DAMAGE_TYPE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
              <Select label="How serious does it look?" value={severity} onChange={(event) => setSeverity(event.target.value)}>
                <option value="">Not sure</option>
                {(["low", "medium", "high", "critical"] as const).map((level) => (
                  <option key={level} value={level}>
                    {SEVERITY_LABELS[level]}
                  </option>
                ))}
              </Select>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Where is it?" description="Choose your area and give the location." />
          <CardBody className="space-y-4">
            <Select
              label="Area (jurisdiction)"
              value={jurisdictionId}
              onChange={(event) => setJurisdictionId(event.target.value)}
              error={errors.jurisdiction_id}
              required
            >
              <option value="">Select an area</option>
              {jurisdictions.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} ({item.code})
                </option>
              ))}
            </Select>
            <Input
              label="Address or landmark"
              placeholder="Example: Main Road, opposite the bus stand"
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              maxLength={255}
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <Input
                label="Latitude"
                inputMode="decimal"
                placeholder="12.971600"
                value={latitude}
                onChange={(event) => setLatitude(event.target.value)}
                error={errors.latitude}
                required
              />
              <Input
                label="Longitude"
                inputMode="decimal"
                placeholder="77.594600"
                value={longitude}
                onChange={(event) => setLongitude(event.target.value)}
                error={errors.longitude}
                required
              />
            </div>
            <Button variant="secondary" size="sm" onClick={useMyLocation} loading={locating}>
              <CameraIcon className="hidden" />
              Use my current location
            </Button>
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Photo evidence"
            description={`Optional. Up to ${MAX_REPORT_IMAGES} images, ${MAX_IMAGE_MB} MB each.`}
          />
          <CardBody className="space-y-3">
            {errors.files && <Alert tone="error">{errors.files}</Alert>}
            <label
              htmlFor="report-images"
              className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center hover:border-brand-400 hover:bg-brand-50/40"
            >
              <CameraIcon className="h-6 w-6 text-slate-500" />
              <span className="text-sm font-medium text-slate-700">Add photos of the damage</span>
              <span className="text-xs text-slate-500">
                {remainingSlots > 0 ? `${remainingSlots} more allowed` : "Image limit reached"}
              </span>
              <input
                id="report-images"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                className="sr-only"
                disabled={remainingSlots <= 0}
                onChange={handleFiles}
              />
            </label>
            {files.length > 0 && (
              <ul className="space-y-2">
                {files.map((file, index) => (
                  <li
                    key={`${file.name}-${index}`}
                    className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
                  >
                    <span className="min-w-0 truncate text-slate-700">
                      {file.name} <span className="text-xs text-slate-500">· {formatBytes(file.size)}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => removeFile(index)}
                      className="shrink-0 text-xs font-semibold text-red-600 hover:text-red-700"
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <div className="flex flex-col gap-3 sm:flex-row">
          <Button type="submit" size="lg" loading={submitting} fullWidth className="sm:w-auto">
            Submit report
          </Button>
          <Button type="button" variant="secondary" size="lg" onClick={() => navigate("/citizen")} fullWidth className="sm:w-auto">
            Cancel
          </Button>
        </div>
      </form>
    </div>
  );
}
