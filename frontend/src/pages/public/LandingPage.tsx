import { Link } from "react-router-dom";
import { LogoMark } from "../../components/Icons";

export function LandingPage() {
  return (
    <div className="min-h-screen flex flex-col bg-light-surface text-light-on-surface font-body antialiased">
      {/* Top Navigation */}
      <header className="w-full bg-light-surface-container-lowest border-b border-light-outline-variant">
        <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-md flex items-center justify-between gap-gutter-md">
          <a
            href="#top"
            className="flex items-center gap-gutter-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary rounded"
          >
            <LogoMark className="h-8 w-8" />
            <span data-design-text-token="title-md" className="font-headline text-title-md text-light-on-surface">
              Sarvya
            </span>
          </a>
          <nav aria-label="Primary actions" className="flex items-center gap-gutter-md">
            <a
              href="#pipeline"
              className="hidden sm:inline-flex items-center px-3 py-2 rounded text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface"
            >
              <span data-design-text-token="label-lg">Pipeline</span>
            </a>
            <a
              href="#how-it-works"
              className="hidden sm:inline-flex items-center px-3 py-2 rounded text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface"
            >
              <span data-design-text-token="label-lg">How it works</span>
            </a>
            <a
              href="#roles"
              className="hidden sm:inline-flex items-center px-3 py-2 rounded text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface"
            >
              <span data-design-text-token="label-lg">Roles</span>
            </a>
            <Link
              to="/login"
              className="inline-flex items-center justify-center gap-2 px-3 py-2 rounded text-light-on-surface-variant font-body text-label-lg transition-colors duration-state-change ease-state-change hover:text-light-on-surface hover:bg-light-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
            >
              <span data-design-text-token="label-lg">Authority workspace</span>
            </Link>
            <a
              href="#pipeline"
              className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded bg-light-primary-container text-light-on-primary font-body text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2"
            >
              <span data-design-text-token="label-lg">How Sarvya works</span>
            </a>
          </nav>
        </div>
      </header>

      <main id="top" className="flex-1 flex flex-col gap-section py-section">
        {/* Hero Section */}
        <section className="w-full max-w-7xl mx-auto px-gutter-lg">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-xl items-center">
            <div className="lg:col-span-6 flex flex-col gap-gutter-lg">
              <div className="flex flex-col gap-gutter-md">
                <div className="inline-flex items-center gap-gutter-sm self-start px-3 py-1 rounded-full bg-light-secondary-container text-light-on-secondary-container">
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    radar
                  </span>
                  <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase">
                    ROAD INFRASTRUCTURE INTELLIGENCE
                  </span>
                </div>

                <h1
                  data-design-text-token="display-lg"
                  className="font-display text-display-lg-mobile md:text-display-lg text-light-on-surface text-balance"
                >
                  From road damage reports to accountable repairs.
                </h1>

                <p
                  data-design-text-token="body-lg"
                  className="font-body text-body-lg text-light-on-surface-variant text-pretty max-w-prose"
                >
                  Sarvya helps communities and road authorities turn geotagged road-damage reports into reviewable
                  cases. AI assists with image screening; location-aware workflows help authorities assess, prioritize,
                  assign and verify repairs.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-gutter-md">
                <a
                  href="#pipeline"
                  className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded bg-light-primary-container text-light-on-primary font-body text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2"
                >
                  <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                    photo_camera
                  </span>
                  <span data-design-text-token="label-lg">Explore the reporting workflow</span>
                </a>
                <Link
                  to="/login"
                  className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant font-body text-label-lg shadow-sm transition-colors duration-state-change ease-state-change hover:bg-light-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary focus-visible:ring-offset-2"
                >
                  <span data-design-text-token="label-lg">Authority workspace</span>
                </Link>
              </div>

              {/* Key Pipeline Metrics Strip */}
              <div className="grid grid-cols-3 gap-gutter-md pt-gutter-md border-t border-light-outline-variant">
                <div className="flex flex-col gap-gutter-xs">
                  <span
                    data-design-text-token="headline-md"
                    className="font-headline text-headline-md text-light-primary tabular-nums"
                  >
                    4 damage classes
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    YOLO-assisted screening
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <span
                    data-design-text-token="headline-md"
                    className="font-headline text-headline-md text-light-tertiary-container tabular-nums"
                  >
                    Report → case
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Related evidence grouped
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <span
                    data-design-text-token="headline-md"
                    className="font-headline text-headline-md text-success tabular-nums"
                  >
                    End to end
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Report-to-repair workflow
                  </span>
                </div>
              </div>
            </div>

            {/* Right Column: Hero Visual Frame */}
            <div className="lg:col-span-6">
              <div className="rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md shadow-sm flex flex-col gap-gutter-md">
                <div className="rounded overflow-hidden bg-light-surface-container-low">
                  <img
                    src="https://lh3.googleusercontent.com/aida/ALJJyrC1cd5gijVkyAz-n4aXw8eMGjb9zPg7hSD-v9EuOR_YpFMB7i2uPUymz0GL4akQGfN9uR39wSeTra9dkeVoRzd_IjIXOkVxGiNtBjZEDd23Pa3LDfDQcTRlfYdVl535vgo5SW8VEF0fNXNNDA-IjdxnqcnVFH0663sh7KeN-aSXGXblAWPk_l_oz4_zGk06gU3BIzwXiozkKcjTSmKQPAcpgPT27gr1JlKDJL4eosA7t7g0uIWSvGDd"
                    alt="Illustrative road infrastructure visual"
                    className="w-full h-72 sm:h-80 object-cover"
                  />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-gutter-sm px-gutter-xs">
                  <div className="flex items-center gap-gutter-sm">
                    <span
                      className="inline-block w-2.5 h-2.5 rounded-full bg-light-tertiary-container"
                      aria-hidden="true"
                    />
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
        </section>

        {/* Section 2: The 7-Step Closed-Loop Pipeline */}
        <section id="pipeline" className="w-full max-w-7xl mx-auto px-gutter-lg flex flex-col gap-gutter-lg">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-xs">
              <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-primary-container">
                FROM REPORT TO RESOLUTION
              </span>
            </div>
            <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant shrink-0">
              A traceable maintenance workflow
            </span>
          </div>

          <div className="rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm">
            <ol className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-gutter-lg lg:gap-gutter-sm items-start">
              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-light-primary-container text-light-on-primary flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">photo_camera</span>
                  </div>
                  <div className="hidden lg:flex flex-1 items-center" aria-hidden="true">
                    <span className="h-px flex-1 bg-light-outline-variant" />
                    <span className="material-symbols-outlined text-body-md text-light-primary-container">
                      chevron_right
                    </span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs lg:pr-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-primary-container tabular-nums">
                      01
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Report
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Submit a road photo with the device location and its reported accuracy, when available.
                  </p>
                </div>
              </li>

              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-light-secondary-container text-light-on-secondary-container flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">model_training</span>
                  </div>
                  <div className="hidden lg:flex flex-1 items-center" aria-hidden="true">
                    <span className="h-px flex-1 bg-light-outline-variant" />
                    <span className="material-symbols-outlined text-body-md text-light-primary-container">
                      chevron_right
                    </span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs lg:pr-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-primary-container tabular-nums">
                      02
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Verify
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    AI screens the image for supported damage categories; uncertain or missed cases can still need human
                    review.
                  </p>
                </div>
              </li>

              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-light-secondary-container text-light-on-secondary-container flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">merge_type</span>
                  </div>
                  <div className="hidden lg:flex flex-1 items-center" aria-hidden="true">
                    <span className="h-px flex-1 bg-light-outline-variant" />
                    <span className="material-symbols-outlined text-body-md text-light-primary-container">
                      chevron_right
                    </span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs lg:pr-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-primary-container tabular-nums">
                      03
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Merge
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Reports that appear to show the same physical damage can be linked to one case after location and
                    evidence checks.
                  </p>
                </div>
              </li>

              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-warning-container text-on-warning-container flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">analytics</span>
                  </div>
                  <div className="hidden lg:flex flex-1 items-center" aria-hidden="true">
                    <span className="h-px flex-1 bg-light-outline-variant" />
                    <span className="material-symbols-outlined text-body-md text-light-primary-container">
                      chevron_right
                    </span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs lg:pr-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-tertiary-container tabular-nums">
                      04
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Rate
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Separate damage cases contribute to area-level hotspots; a report threshold can trigger zone-level
                    review.
                  </p>
                </div>
              </li>

              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-light-secondary-container text-light-on-secondary-container flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">assignment_ind</span>
                  </div>
                  <div className="hidden lg:flex flex-1 items-center" aria-hidden="true">
                    <span className="h-px flex-1 bg-light-outline-variant" />
                    <span className="material-symbols-outlined text-body-md text-light-primary-container">
                      chevron_right
                    </span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs lg:pr-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-primary-container tabular-nums">
                      05
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Assign
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Authorities review evidence and use transparent priority factors to plan work.
                  </p>
                </div>
              </li>

              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-light-secondary-container text-light-on-secondary-container flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">construction</span>
                  </div>
                  <div className="hidden lg:flex flex-1 items-center" aria-hidden="true">
                    <span className="h-px flex-1 bg-light-outline-variant" />
                    <span className="material-symbols-outlined text-body-md text-light-primary-container">
                      chevron_right
                    </span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs lg:pr-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-primary-container tabular-nums">
                      06
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Repair
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Repair teams record the work and submit a post-repair photo for review.
                  </p>
                </div>
              </li>

              <li className="relative flex flex-col gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <div className="w-10 h-10 rounded-full bg-success-container text-on-success-container flex items-center justify-center shrink-0 z-10">
                    <span className="material-symbols-outlined text-title-md">verified</span>
                  </div>
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <div className="flex items-center gap-gutter-xs">
                    <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-success tabular-nums">
                      07
                    </span>
                    <h3 data-design-text-token="title-md" className="font-title text-title-md text-light-on-surface">
                      Confirm
                    </h3>
                  </div>
                  <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    An authorized reviewer checks the repair evidence before closing a case; road-condition indicators
                    update from verified records.
                  </p>
                </div>
              </li>
            </ol>
          </div>
        </section>

        {/* Section 3: Information About the Platform */}
        <section id="how-it-works" className="w-full max-w-7xl mx-auto px-gutter-lg flex flex-col gap-gutter-lg">
          <div className="flex flex-col gap-gutter-sm">
            <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-primary-container">
              WHY PAVEXA
            </span>
            <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
              Better evidence for maintenance decisions
            </h2>
            <p data-design-text-token="body-lg" className="font-body text-body-lg text-light-on-surface-variant max-w-prose text-pretty">
              Sarvya brings photos, location context, AI-assisted screening and case history into one workflow. It
              supports—not replaces—field inspection and authority decisions.
            </p>
          </div>

          <div className="rounded-md border border-light-outline-variant bg-light-surface-container-low p-gutter-md">
            <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
              <strong className="text-light-on-surface">Important:</strong> AI screening is assistive, not a guarantee.
              A missed detection does not mean a road is safe, and a model prediction alone does not establish physical
              severity or confirm that a repair is complete. Authority review remains part of the workflow.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
            <article className="w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="w-10 h-10 rounded bg-light-secondary-container flex items-center justify-center text-light-on-secondary-container shrink-0">
                  <span className="material-symbols-outlined text-title-md">document_scanner</span>
                </div>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
                  4 supported classes
                </span>
              </div>
              <div className="flex flex-col gap-gutter-xs">
                <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                  AI-assisted image screening
                </h3>
                <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                  The existing YOLO models screen images for four supported road-damage classes. A result with no
                  detected damage means only that the model did not identify a supported class in that image; it does not
                  prove the road is damage-free. Reports can be routed for manual review.
                </p>
              </div>
            </article>

            <article className="w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="w-10 h-10 rounded bg-warning-container flex items-center justify-center text-on-warning-container shrink-0">
                  <span className="material-symbols-outlined text-title-md">pin_drop</span>
                </div>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">
                  Related reports → one case
                </span>
              </div>
              <div className="flex flex-col gap-gutter-xs">
                <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                  Case matching and area-level signals
                </h3>
                <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                  A new valid report can create a case immediately. Later reports are linked only when evidence suggests
                  the same physical damage. A configurable number of distinct reports in an area can raise a hotspot for
                  authority review; it does not automatically mean one pothole is more severe.
                </p>
              </div>
            </article>

            <article className="w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="w-10 h-10 rounded bg-success-container flex items-center justify-center text-on-success-container shrink-0">
                  <span className="material-symbols-outlined text-title-md">trending_up</span>
                </div>
                <span data-design-text-token="mono-sm" className="font-mono text-mono-sm text-light-on-surface-variant">
                  Repair evidence
                </span>
              </div>
              <div className="flex flex-col gap-gutter-xs">
                <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                  Human-reviewed repair confirmation
                </h3>
                <p data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant text-pretty">
                  Teams submit after-repair evidence tied to the case location. AI checks can assist the review, but an
                  authorized reviewer makes the closure decision. Road-condition indicators should reflect verified
                  cases and inspection coverage—not imply that uninspected roads are safe.
                </p>
              </div>
            </article>
          </div>
        </section>

        {/* Section 4: Built for Three Roles */}
        <section id="roles" className="w-full max-w-7xl mx-auto px-gutter-lg flex flex-col gap-gutter-lg">
          <div className="flex flex-col gap-gutter-sm">
            <span data-design-text-token="label-sm" className="font-label text-label-sm uppercase text-light-primary-container">
              ACCESS &amp; WORKSPACES
            </span>
            <h2 data-design-text-token="headline-lg" className="font-headline text-headline-lg text-light-on-surface">
              Built for three roles
            </h2>
            <p data-design-text-token="body-lg" className="font-body text-body-lg text-light-on-surface-variant max-w-prose text-pretty">
              Role-specific workspaces keep reporting, operational decisions and system administration separate, with
              access enforced by the backend.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
            <article className="w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
              <div className="w-10 h-10 rounded bg-light-surface-container-low flex items-center justify-center text-light-primary shrink-0">
                <span className="material-symbols-outlined text-title-md">group</span>
              </div>
              <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                For citizens
              </h3>
              <ul className="flex flex-col gap-gutter-sm">
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Submit road-damage photos with location context
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Receive an AI-assisted screening result; uncertain cases can be reviewed manually
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Track submitted reports and linked case progress
                  </span>
                </li>
              </ul>
            </article>

            <article className="w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
              <div className="w-10 h-10 rounded bg-light-surface-container-low flex items-center justify-center text-light-primary shrink-0">
                <span className="material-symbols-outlined text-title-md">verified_user</span>
              </div>
              <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                For authorities
              </h3>
              <ul className="flex flex-col gap-gutter-sm">
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Review evidence-backed cases within the assigned jurisdiction
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Link corroborating reports for the same damage and review area-level hotspots
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Record repair work and submit after-photos for authorized verification
                  </span>
                </li>
              </ul>
            </article>

            <article className="w-full h-full rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg shadow-sm flex flex-col gap-gutter-md">
              <div className="w-10 h-10 rounded bg-light-surface-container-low flex items-center justify-center text-light-primary shrink-0">
                <span className="material-symbols-outlined text-title-md">map</span>
              </div>
              <h3 data-design-text-token="headline-md" className="font-headline text-headline-md text-light-on-surface">
                For administrators
              </h3>
              <ul className="flex flex-col gap-gutter-sm">
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Manage users, roles and map jurisdictions
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Configure priority factors and area-level escalation thresholds
                  </span>
                </li>
                <li className="flex items-start gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-md text-light-primary shrink-0">
                    check_circle
                  </span>
                  <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
                    Review case evidence, configuration history and audit records
                  </span>
                </li>
              </ul>
            </article>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="w-full border-t border-light-outline-variant bg-light-surface-container-lowest">
        <div className="max-w-7xl mx-auto px-gutter-lg py-gutter-lg flex flex-wrap items-center justify-between gap-gutter-md">
          <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
            Sarvya · Road damage reporting and maintenance coordination
          </span>
          <span data-design-text-token="body-md" className="font-body text-body-md text-light-on-surface-variant">
            AI-assisted · Human-reviewed
          </span>
        </div>
      </footer>
    </div>
  );
}
