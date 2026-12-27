import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LogoMark } from "../../components/Icons";
import { Reveal } from "../../components/ui/Reveal";

const PIPELINE_STEPS = [
  {
    num: "01",
    name: "Report",
    icon: "photo_camera",
    circleClass: "bg-light-on-primary text-light-primary shadow-sm",
    description: "Submit a road photo with the device location and its reported accuracy, when available.",
    popupAlign: "lg:left-0 lg:translate-x-0",
    arrowAlign: "lg:left-9 lg:translate-x-0",
  },
  {
    num: "02",
    name: "Verify",
    icon: "model_training",
    circleClass: "bg-light-primary-container text-light-on-primary border border-light-on-primary-container",
    description: "AI screens the image for supported damage categories; uncertain or missed cases can still need human review.",
    popupAlign: "lg:left-1/2 lg:-translate-x-1/2",
    arrowAlign: "lg:left-1/2 lg:-translate-x-1/2",
  },
  {
    num: "03",
    name: "Merge",
    icon: "merge_type",
    circleClass: "bg-light-primary-container text-light-on-primary border border-light-on-primary-container",
    description: "Reports that appear to show the same physical damage can be linked to one case after location and evidence checks.",
    popupAlign: "lg:left-1/2 lg:-translate-x-1/2",
    arrowAlign: "lg:left-1/2 lg:-translate-x-1/2",
  },
  {
    num: "04",
    name: "Rate",
    icon: "analytics",
    circleClass: "bg-warning-container text-on-warning-container shadow-sm",
    description: "Separate damage cases contribute to area-level hotspots; a report threshold can trigger zone-level review.",
    popupAlign: "lg:left-1/2 lg:-translate-x-1/2",
    arrowAlign: "lg:left-1/2 lg:-translate-x-1/2",
  },
  {
    num: "05",
    name: "Assign",
    icon: "assignment_ind",
    circleClass: "bg-light-primary-container text-light-on-primary border border-light-on-primary-container",
    description: "Authorities review evidence and use transparent priority factors to plan work.",
    popupAlign: "lg:left-1/2 lg:-translate-x-1/2",
    arrowAlign: "lg:left-1/2 lg:-translate-x-1/2",
  },
  {
    num: "06",
    name: "Repair",
    icon: "construction",
    circleClass: "bg-light-primary-container text-light-on-primary border border-light-on-primary-container",
    description: "Repair teams record the work and submit a post-repair photo for review.",
    popupAlign: "lg:left-1/2 lg:-translate-x-1/2",
    arrowAlign: "lg:left-1/2 lg:-translate-x-1/2",
  },
  {
    num: "07",
    name: "Confirm",
    icon: "verified",
    circleClass: "bg-success-container text-on-success-container shadow-sm",
    description: "An authorized reviewer checks the repair evidence before closing a case; road-condition indicators update from verified records.",
    popupAlign: "lg:right-0 lg:left-auto lg:translate-x-0",
    arrowAlign: "lg:right-9 lg:left-auto lg:translate-x-0",
  },
] as const;

export function LandingPage() {
  const [scrollProgress, setScrollProgress] = useState(0);

  useEffect(() => {
    const onScroll = () => {
      const doc = document.documentElement;
      const max = doc.scrollHeight - doc.clientHeight;
      setScrollProgress(max > 0 ? Math.min(100, (window.scrollY / max) * 100) : 0);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <div className="min-h-screen flex flex-col bg-light-surface text-light-on-surface font-body antialiased">
      {/* Custom Navbar */}
      <header className="sticky top-0 z-30 w-full bg-light-surface-container-lowest/95 backdrop-blur border-b border-light-outline-variant">
        <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-sm flex items-center justify-between gap-gutter-md">
          {/* Brand Mark + Wordmark */}
          <a
            href="#top"
            className="flex items-center gap-gutter-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary rounded-md"
          >
            <LogoMark className="h-9 w-9" />
            <div className="flex items-center gap-gutter-sm">
              <span data-design-text-token="title-md" className="font-headline text-title-md text-light-on-surface">
                Sarvya
              </span>
              <span
                data-design-text-token="mono-sm"
                className="hidden sm:inline-flex font-mono text-mono-sm px-2 py-0.5 rounded bg-light-secondary-container text-light-on-secondary-container"
              >
                CIVIC AI
              </span>
            </div>
          </a>

          {/* Center Segmented Pill Navigation */}
          <nav
            aria-label="Primary navigation"
            className="hidden lg:flex items-center gap-gutter-xs p-1 rounded-full bg-light-surface-container-low border border-light-outline-variant"
          >
            <a
              href="#pipeline"
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-light-surface-container-lowest text-light-on-surface shadow-sm font-body text-label-lg transition-colors duration-state-change ease-state-change"
            >
              <span data-design-text-token="label-lg">Pipeline</span>
            </a>
            <a
              href="#how-it-works"
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface hover:bg-light-surface-container-lowest"
            >
              <span data-design-text-token="label-lg">How it works</span>
            </a>
            <a
              href="#roles"
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface hover:bg-light-surface-container-lowest"
            >
              <span data-design-text-token="label-lg">Roles</span>
            </a>
            <a
              href="#page-end"
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface hover:bg-light-surface-container-lowest"
            >
              <span data-design-text-token="label-lg">System info</span>
            </a>
          </nav>

          {/* Right Action Pair */}
          <div className="flex items-center gap-gutter-sm">
            <Link
              to="/login"
              className="hidden sm:inline-flex items-center justify-center gap-2 px-3 py-2 rounded-full text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface hover:bg-light-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
            >
              <span data-design-text-token="label-lg">Sign in</span>
            </Link>
            <Link
              to="/register"
              className="group inline-flex items-center justify-center gap-2 px-5 py-2 rounded-full bg-light-primary text-light-on-primary font-body text-label-lg transition-all duration-200 hover:bg-light-primary-container hover:-translate-y-0.5 hover:shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2"
            >
              <span data-design-text-token="label-lg">Get started</span>
              <span className="material-symbols-outlined text-body-md transition-transform duration-200 group-hover:translate-x-0.5" aria-hidden="true">
                arrow_forward
              </span>
            </Link>
          </div>
        </div>
        {/* Subtle scroll progress bar */}
        <div
          aria-hidden="true"
          className="h-0.5 bg-light-primary-container transition-[width] duration-75"
          style={{ width: `${scrollProgress}%` }}
        />
      </header>

      <main id="top" className="flex-1 flex flex-col gap-section py-gutter-xl">
        {/* Section 1: Hero */}
        <section className="w-full max-w-7xl mx-auto px-gutter-lg pt-gutter-md">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-xl items-center">
            {/* Left Column */}
            <div className="lg:col-span-6 flex flex-col gap-gutter-lg">
              <div className="flex flex-col gap-gutter-md">
                <div
                  className="animate-fade-up inline-flex items-center gap-gutter-sm self-start px-3.5 py-1.5 rounded-full bg-light-primary text-light-on-primary"
                  style={{ animationDelay: "40ms" }}
                >
                  <span className="material-symbols-outlined text-body-md text-light-on-tertiary-container" aria-hidden="true">
                    radar
                  </span>
                  <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                    ROAD INFRASTRUCTURE INTELLIGENCE
                  </span>
                </div>

                <h1
                  data-design-text-token="display-lg"
                  className="animate-fade-up font-display text-display-lg-mobile md:text-display-lg text-light-on-surface text-balance"
                  style={{ animationDelay: "120ms" }}
                >
                  From road damage reports to{" "}
                  <span className="inline-block px-2.5 py-0.5 rounded bg-warning-container text-on-warning-container">
                    accountable repairs.
                  </span>
                </h1>

                <p
                  data-design-text-token="body-lg"
                  className="animate-fade-up font-body text-body-lg text-light-on-surface-variant text-pretty max-w-prose"
                  style={{ animationDelay: "200ms" }}
                >
                  Sarvya helps communities and road authorities turn geotagged road-damage reports into reviewable cases.
                  AI assists with image screening; location-aware workflows help authorities assess, prioritize, assign
                  and verify repairs.
                </p>
              </div>

              <div className="animate-fade-up flex flex-wrap items-center gap-gutter-md" style={{ animationDelay: "280ms" }}>
                <Link
                  to="/register"
                  className="group inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-light-primary-container text-light-on-primary font-body text-label-lg shadow-sm transition-all duration-200 hover:bg-light-primary hover:-translate-y-0.5 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2"
                >
                  <span className="material-symbols-outlined text-title-md transition-transform duration-200 group-hover:scale-110" aria-hidden="true">
                    photo_camera
                  </span>
                  <span data-design-text-token="label-lg">Report road damage</span>
                </Link>
                <Link
                  to="/login"
                  className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant font-body text-label-lg shadow-sm transition-all duration-200 hover:bg-light-surface-container-low hover:border-light-primary-container/50 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2"
                >
                  <span data-design-text-token="label-lg">Authority workspace</span>
                </Link>
              </div>

              {/* Key Pipeline Metrics Strip */}
              <div
                className="animate-fade-up grid grid-cols-3 gap-gutter-md pt-gutter-md border-t border-light-outline-variant"
                style={{ animationDelay: "360ms" }}
              >
                <div className="flex flex-col gap-gutter-xs">
                  <span data-design-text-token="headline-md" className="font-headline text-headline-md text-light-primary tabular-nums">
                    4 damage classes
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    YOLO-assisted screening
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <span data-design-text-token="headline-md" className="font-headline text-headline-md text-light-tertiary-container tabular-nums">
                    Report → case
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Related evidence grouped
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <span data-design-text-token="headline-md" className="font-headline text-headline-md text-success tabular-nums">
                    End to end
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Report-to-repair workflow
                  </span>
                </div>
              </div>
            </div>

            {/* Right Column: Layered Hero Visual Frame */}
            <div className="lg:col-span-6 animate-fade-up" style={{ animationDelay: "180ms" }}>
              <div className="group relative p-gutter-sm">
                <div
                  className="absolute inset-0 translate-x-2 translate-y-2 rounded-lg bg-light-primary-container transition-transform duration-300 group-hover:translate-x-3 group-hover:translate-y-3"
                  aria-hidden="true"
                />
                <div className="relative rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md shadow-md flex flex-col gap-gutter-md transition-transform duration-300 group-hover:-translate-y-0.5">
                  <div className="relative rounded overflow-hidden bg-light-surface-container-low border border-light-outline-variant">
                    <img
                      src="/hero-road.jpg"
                      alt="Road damage detection example showing a highlighted D20 alligator crack"
                      className="w-full h-72 sm:h-80 object-cover transition-transform duration-500 ease-out group-hover:scale-[1.03]"
                    />
                    <div className="absolute top-3 left-3 px-2.5 py-1 rounded bg-light-tertiary-container text-light-on-primary font-mono text-mono-sm">
                      <span data-design-text-token="mono-sm">D20 Alligator Crack · Illustrative</span>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm px-gutter-xs">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="inline-block w-2.5 h-2.5 rounded-full bg-light-tertiary-container" aria-hidden="true" />
                      <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface tabular-nums">
                        ILLUSTRATIVE WORKFLOW
                      </span>
                    </div>
                    <span
                      data-design-text-token="label-sm"
                      className="font-label text-label-sm px-2.5 py-0.5 rounded-full bg-warning-container text-on-warning-container tabular-nums"
                    >
                      Example status · not live data
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 2: Dark-Teal 7-Step Closed-Loop Pipeline (centered, names only by default, hover popup) */}
        <section id="pipeline" className="w-full max-w-7xl mx-auto px-gutter-lg">
          <Reveal variant="scale">
          <div className="rounded-lg bg-light-primary text-light-on-primary p-gutter-xl shadow-md flex flex-col gap-gutter-xl">
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <div className="inline-flex items-center gap-gutter-xs self-start px-3 py-1 rounded-full bg-light-primary-container text-light-on-primary-container">
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    route
                  </span>
                  <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                    FROM REPORT TO RESOLUTION
                  </span>
                </div>
                <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-primary">
                  Seven connected steps, one accountable loop
                </h2>
              </div>
              <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-primary-container shrink-0">
                Hover any step for details
              </span>
            </div>

            <ol className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-md lg:flex lg:items-start lg:justify-between lg:gap-2">
              {PIPELINE_STEPS.map((step, index) => {
                const isLast = index === PIPELINE_STEPS.length - 1;
                return (
                  <Fragment key={step.name}>
                    <li className="group relative flex flex-col items-center gap-gutter-xs text-center lg:w-20 lg:shrink-0">
                      <button
                        type="button"
                        aria-describedby={`pipeline-tip-${step.name.toLowerCase()}`}
                        className={`w-11 h-11 rounded-full ${step.circleClass} flex items-center justify-center shrink-0 z-10 cursor-pointer transition-transform duration-state-change ease-state-change group-hover:scale-105 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-on-primary focus-visible:ring-offset-2 focus-visible:ring-offset-light-primary`}
                      >
                        <span className="material-symbols-outlined text-title-md">{step.icon}</span>
                      </button>
                      <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-primary cursor-default">
                        {step.name}
                      </h3>

                      {/* Hover / focus popup */}
                      <div
                        id={`pipeline-tip-${step.name.toLowerCase()}`}
                        role="tooltip"
                        className={`pointer-events-none absolute left-1/2 -translate-x-1/2 top-full z-30 mt-3 w-64 rounded-md border border-light-outline-variant bg-light-surface-container-lowest p-3.5 text-left shadow-panel opacity-0 invisible transition-opacity duration-state-change ease-state-change group-hover:opacity-100 group-hover:visible group-focus-within:opacity-100 group-focus-within:visible ${step.popupAlign}`}
                      >
                        <span
                          aria-hidden="true"
                          className={`absolute -top-1.5 left-1/2 -translate-x-1/2 h-3 w-3 rotate-45 border-l border-t border-light-outline-variant bg-light-surface-container-lowest ${step.arrowAlign}`}
                        />
                        <p className="font-title text-label-lg text-light-on-surface">{step.name}</p>
                        <p className="mt-1 font-body text-body-md text-light-on-surface-variant text-pretty">
                          {step.description}
                        </p>
                      </div>
                    </li>
                    {!isLast && (
                      <li className="hidden lg:flex flex-1 items-center mt-5 -mx-2" aria-hidden="true">
                        <span className="h-px flex-1 bg-light-on-primary-container/60" />
                        <span className="material-symbols-outlined text-body-md text-light-on-primary-container -ml-1">
                          chevron_right
                        </span>
                      </li>
                    )}
                  </Fragment>
                );
              })}
            </ol>
          </div>
          </Reveal>
        </section>

        {/* Section 3: Why Sarvya (Asymmetric Bento) */}
        <section id="how-it-works" className="w-full max-w-7xl mx-auto px-gutter-lg flex flex-col gap-gutter-lg">
          <Reveal>
          <div className="flex flex-col gap-gutter-sm">
            <div className="inline-flex items-center gap-gutter-xs self-start px-3 py-1 rounded-full bg-light-secondary-container text-light-on-secondary-container">
              <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                WHY SARVYA
              </span>
            </div>
            <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
              Better evidence for maintenance decisions
            </h2>
            <p data-design-text-token="body-lg" className="font-body text-body-lg text-light-on-surface-variant max-w-prose text-pretty">
              Sarvya brings photos, location context, AI-assisted screening and case history into one workflow. It
              supports—not replaces—field inspection and authority decisions.
            </p>
          </div>
          </Reveal>

          {/* Assistive-AI Notice Banner */}
          <Reveal delay={80}>
          <div className="rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-gutter-md flex flex-col sm:flex-row items-start sm:items-center gap-gutter-md shadow-sm transition-shadow duration-200 hover:shadow-md">
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-warning-container text-on-warning-container shrink-0">
              <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                info
              </span>
              <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                Important
              </span>
            </div>
            <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
              AI screening is assistive, not a guarantee. A missed detection does not mean a road is safe, and a model
              prediction alone does not establish physical severity or confirm that a repair is complete. Authority review
              remains part of the workflow.
            </p>
          </div>
          </Reveal>

          {/* Asymmetric Bento Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
            <Reveal delay={120} className="lg:col-span-5 h-full">
            <article className="group w-full h-full rounded-lg bg-light-secondary-container p-gutter-xl flex flex-col justify-between gap-gutter-lg transition-all duration-300 hover:-translate-y-1 hover:shadow-md">
              <div className="flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between gap-gutter-sm">
                  <div className="w-12 h-12 rounded-full bg-light-primary text-light-on-primary flex items-center justify-center shrink-0 transition-transform duration-300 group-hover:scale-110">
                    <span className="material-symbols-outlined text-title-md">document_scanner</span>
                  </div>
                  <span
                    data-design-text-token="mono-sm"
                    className="font-mono text-mono-sm px-3 py-1 rounded-full bg-light-surface-container-lowest text-light-on-surface tabular-nums"
                  >
                    4 supported classes
                  </span>
                </div>
                <h3 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
                  AI-assisted image screening
                </h3>
                <p data-design-text-token="body-lg" className="font-body text-body-lg text-light-on-surface text-pretty">
                  The existing YOLO models screen images for four supported road-damage classes. A result with no
                  detected damage means only that the model did not identify a supported class in that image; it does not
                  prove the road is damage-free. Reports can be routed for manual review.
                </p>
              </div>
              <div className="flex flex-wrap gap-gutter-xs pt-gutter-md border-t border-light-outline-variant">
                <span
                  data-design-text-token="mono-sm"
                  className="font-mono text-mono-sm px-2.5 py-1 rounded bg-light-surface-container-lowest text-light-primary"
                >
                  YOLO-assisted
                </span>
                <span
                  data-design-text-token="mono-sm"
                  className="font-mono text-mono-sm px-2.5 py-1 rounded bg-light-surface-container-lowest text-light-primary"
                >
                  Manual fallback
                </span>
              </div>
            </article>
            </Reveal>

            <div className="lg:col-span-7 flex flex-col gap-gutter-lg">
              <Reveal delay={180}>
              <article className="group w-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col sm:flex-row items-start gap-gutter-lg transition-all duration-300 hover:-translate-y-1 hover:border-light-primary-container/40 hover:shadow-md">
                <div className="w-12 h-12 rounded-lg bg-warning-container flex items-center justify-center text-on-warning-container shrink-0 transition-transform duration-300 group-hover:scale-110">
                  <span className="material-symbols-outlined text-title-md">pin_drop</span>
                </div>
                <div className="flex flex-col gap-gutter-xs flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                      Case matching and area-level signals
                    </h3>
                    <span
                      data-design-text-token="mono-sm"
                      className="font-mono text-mono-sm px-2.5 py-0.5 rounded-full bg-warning-container text-on-warning-container tabular-nums"
                    >
                      Related reports → one case
                    </span>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    A new valid report can create a case immediately. Later reports are linked only when evidence suggests
                    the same physical damage. A configurable number of distinct reports in an area can raise a hotspot
                    for authority review; it does not automatically mean one pothole is more severe.
                  </p>
                </div>
              </article>
              </Reveal>

              <Reveal delay={240}>
              <article className="group w-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col sm:flex-row items-start gap-gutter-lg transition-all duration-300 hover:-translate-y-1 hover:border-light-primary-container/40 hover:shadow-md">
                <div className="w-12 h-12 rounded-lg bg-success-container flex items-center justify-center text-on-success-container shrink-0 transition-transform duration-300 group-hover:scale-110">
                  <span className="material-symbols-outlined text-title-md">trending_up</span>
                </div>
                <div className="flex flex-col gap-gutter-xs flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                      Human-reviewed repair confirmation
                    </h3>
                    <span
                      data-design-text-token="mono-sm"
                      className="font-mono text-mono-sm px-2.5 py-0.5 rounded-full bg-success-container text-on-success-container"
                    >
                      Repair evidence
                    </span>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Teams submit after-repair evidence tied to the case location. AI checks can assist the review, but an
                    authorized reviewer makes the closure decision. Road-condition indicators should reflect verified cases
                    and inspection coverage—not imply that uninspected roads are safe.
                  </p>
                </div>
              </article>
              </Reveal>
            </div>
          </div>
        </section>

        {/* Section 4: Built for Three Roles */}
        <section id="roles" className="w-full max-w-7xl mx-auto px-gutter-lg flex flex-col gap-gutter-lg">
          <Reveal>
          <div className="flex flex-col gap-gutter-sm">
            <div className="inline-flex items-center gap-gutter-xs self-start px-3 py-1 rounded-full bg-light-secondary-container text-light-on-secondary-container">
              <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                ACCESS &amp; WORKSPACES
              </span>
            </div>
            <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
              Built for three roles
            </h2>
            <p data-design-text-token="body-lg" className="font-body text-body-lg text-light-on-surface-variant max-w-prose text-pretty">
              Role-specific workspaces keep reporting, operational decisions and system administration separate, with
              access enforced by the backend.
            </p>
          </div>
          </Reveal>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
            <Reveal delay={60} className="h-full">
            <article className="group w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md transition-all duration-300 hover:-translate-y-1 hover:border-light-primary-container/40 hover:shadow-md">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="w-11 h-11 rounded-full bg-light-secondary-container flex items-center justify-center text-light-on-secondary-container shrink-0 transition-transform duration-300 group-hover:scale-110">
                  <span className="material-symbols-outlined text-title-md">group</span>
                </div>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
                  PUBLIC
                </span>
              </div>
              <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                For citizens
              </h3>
              <ul className="flex flex-col gap-gutter-sm flex-1">
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">check_circle</span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Submit road-damage photos with location context
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">check_circle</span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Receive an AI-assisted screening result; uncertain cases can be reviewed manually
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">check_circle</span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Track submitted reports and linked case progress
                  </span>
                </li>
              </ul>
              <Link
                to="/register"
                className="inline-flex items-center justify-center gap-1.5 rounded-full border border-light-outline-variant bg-light-surface-container-low px-4 py-2 text-xs font-semibold text-light-on-surface hover:bg-light-secondary-container"
              >
                Create citizen account
              </Link>
            </article>
            </Reveal>

            <Reveal delay={140} className="h-full">
            <article className="group w-full h-full rounded-lg bg-light-primary-container text-light-on-primary p-gutter-lg shadow-md flex flex-col gap-gutter-md transition-all duration-300 hover:-translate-y-1 hover:shadow-lg">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="w-11 h-11 rounded-full bg-light-on-primary text-light-primary flex items-center justify-center shrink-0 transition-transform duration-300 group-hover:scale-110">
                  <span className="material-symbols-outlined text-title-md">verified_user</span>
                </div>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-tertiary-container">
                  OPERATIONS
                </span>
              </div>
              <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-primary">
                For authorities
              </h3>
              <ul className="flex flex-col gap-gutter-sm flex-1">
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-on-tertiary-container shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-primary-container">
                    Review evidence-backed cases within the assigned jurisdiction
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-on-tertiary-container shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-primary-container">
                    Link corroborating reports for the same damage and review area-level hotspots
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-on-tertiary-container shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-primary-container">
                    Record repair work and submit after-photos for authorized verification
                  </span>
                </li>
              </ul>
              <Link
                to="/login"
                className="inline-flex items-center justify-center gap-1.5 rounded-full bg-light-on-primary px-4 py-2 text-xs font-semibold text-light-primary hover:bg-light-secondary-container"
              >
                Authority sign in
              </Link>
            </article>
            </Reveal>

            <Reveal delay={220} className="h-full">
            <article className="group w-full h-full rounded-lg bg-light-surface-container p-gutter-lg flex flex-col gap-gutter-md border border-transparent transition-all duration-300 hover:-translate-y-1 hover:border-light-outline-variant hover:shadow-md">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="w-11 h-11 rounded-full bg-warning-container flex items-center justify-center text-on-warning-container shrink-0 transition-transform duration-300 group-hover:scale-110">
                  <span className="material-symbols-outlined text-title-md">map</span>
                </div>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
                  GOVERNANCE
                </span>
              </div>
              <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                For administrators
              </h3>
              <ul className="flex flex-col gap-gutter-sm flex-1">
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">check_circle</span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Manage users, roles and map jurisdictions
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">check_circle</span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Configure priority factors and area-level escalation thresholds
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">check_circle</span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Review case evidence, configuration history and audit records
                  </span>
                </li>
              </ul>
              <Link
                to="/login"
                className="inline-flex items-center justify-center gap-1.5 rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-2 text-xs font-semibold text-light-on-surface hover:bg-light-surface-container-low"
              >
                Admin sign in
              </Link>
            </article>
            </Reveal>
          </div>
        </section>

        {/* Closing Callout Band */}
        <section className="w-full max-w-7xl mx-auto px-gutter-lg">
          <Reveal variant="scale">
          <div className="rounded-lg bg-light-primary text-light-on-primary p-gutter-xl flex flex-col lg:flex-row lg:items-center justify-between gap-gutter-lg shadow-md">
            <div className="flex flex-col gap-gutter-xs max-w-prose">
              <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-tertiary-container uppercase">
                CLOSED-LOOP ROAD MAINTENANCE
              </span>
              <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-primary">
                Ready to turn street photos into verified repairs?
              </h2>
              <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-primary-container">
                Start a geotagged road-damage report or open the authority review queue to prioritize verified cases.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-gutter-md shrink-0">
              <Link
                to="/register"
                className="group inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-warning-container text-on-warning-container font-body text-label-lg transition-all duration-200 hover:bg-light-surface-container-lowest hover:-translate-y-0.5 hover:shadow-sm"
              >
                <span data-design-text-token="label-lg">Start reporting</span>
                <span className="material-symbols-outlined text-body-md transition-transform duration-200 group-hover:translate-x-0.5" aria-hidden="true">
                  arrow_forward
                </span>
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-light-primary-container text-light-on-primary border border-light-on-primary-container font-body text-label-lg transition-all duration-200 hover:bg-light-surface-container-lowest hover:text-light-primary hover:-translate-y-0.5"
              >
                <span data-design-text-token="label-lg">Sign in</span>
              </Link>
            </div>
          </div>
          </Reveal>
        </section>
      </main>

      {/* Page End Information & Structured Footer */}
      <footer id="page-end" className="w-full border-t border-light-outline-variant bg-light-surface-container-lowest">
        <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-xl grid grid-cols-1 md:grid-cols-12 gap-gutter-xl">
          {/* Brand & Mission */}
          <div className="md:col-span-4 flex flex-col gap-gutter-md">
            <div className="flex items-center gap-gutter-sm">
              <LogoMark className="h-8 w-8" />
              <span data-design-text-token="title-md" className="font-headline text-title-md text-light-on-surface">
                Sarvya
              </span>
            </div>
            <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
              Evidence-based road damage reporting and maintenance coordination for communities, field crews, and
              municipal authorities.
            </p>
            <span
              data-design-text-token="mono-sm"
              className="self-start font-mono text-mono-sm px-2.5 py-1 rounded bg-light-surface-container-low text-light-on-surface-variant"
            >
              AI-assisted · Human-reviewed
            </span>
          </div>

          {/* Pipeline Links */}
          <div className="md:col-span-2 flex flex-col gap-gutter-sm">
            <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-on-surface">
              Workflow
            </span>
            <ul className="flex flex-col gap-gutter-xs">
              <li>
                <a href="#pipeline" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  7-step pipeline
                </a>
              </li>
              <li>
                <a href="#how-it-works" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  Image screening
                </a>
              </li>
              <li>
                <a href="#how-it-works" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  Case matching
                </a>
              </li>
              <li>
                <a href="#how-it-works" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  Repair confirmation
                </a>
              </li>
            </ul>
          </div>

          {/* Workspaces Links */}
          <div className="md:col-span-2 flex flex-col gap-gutter-sm">
            <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-on-surface">
              Workspaces
            </span>
            <ul className="flex flex-col gap-gutter-xs">
              <li>
                <Link to="/register" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  For citizens
                </Link>
              </li>
              <li>
                <Link to="/login" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  For authorities
                </Link>
              </li>
              <li>
                <Link to="/login" className="font-body text-body-md text-light-on-surface-variant hover:text-light-on-surface">
                  For administrators
                </Link>
              </li>
            </ul>
          </div>

          {/* Transparency & Screening Scope */}
          <div className="md:col-span-4 flex flex-col gap-gutter-sm rounded-md bg-light-surface-container-low border border-light-outline-variant p-gutter-md">
            <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-primary">
              Screening &amp; Governance Note
            </span>
            <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
              YOLO models screen for 4 supported road-damage categories. Automated checks never replace field inspection;
              authorized reviewers decide physical severity, hotspot escalation, and final case closure.
            </p>
          </div>
        </div>

        {/* Bottom Meta Strip */}
        <div className="border-t border-light-outline-variant bg-light-surface">
          <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
            <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
              Sarvya · Road damage reporting and maintenance coordination
            </span>
            <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
              Report → Verify → Merge → Rate → Assign → Repair → Confirm
            </span>
          </div>
        </div>
      </footer>
    </div>
  );
}
