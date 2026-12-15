import type { ComponentProps } from "react";
import { FeatureGrid } from "@/components/feature-grid";
import { SectionIntro } from "@/components/section-intro";
import { featuresIntro } from "@/lib/content";

/** The homepage's Features, `#features`: its title, what the features are, and their tiles. Another
 * site that shows them (cad.fun's) gives its own `intro`, the features it shows and where their pages
 * are. */
export function FeaturesSection({
  intro = featuresIntro,
  ...grid
}: { intro?: string } & ComponentProps<typeof FeatureGrid>) {
  return (
    <section id="features" aria-labelledby="features-title" className="scroll-mt-20 space-y-4 py-6">
      <SectionIntro section="features" title="Features" description={intro} />
      <FeatureGrid {...grid} />
    </section>
  );
}
