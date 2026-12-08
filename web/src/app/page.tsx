import { Hero } from "@/components/hero";
import { ProofStrip } from "@/components/proof-strip";
import { HowSteps } from "@/components/how-steps";
import { AgentsSection } from "@/components/agents-section";
import { ReviewerCard } from "@/components/reviewer-card";

// One job: get a developer to run the guided demo, and give their security reviewer one
// page to read. Five sections; the footer is the layout's.
export default function Home() {
  return (
    <main id="main" className="flex-1">
      <Hero />
      <ProofStrip />
      <HowSteps />
      <AgentsSection />
      <ReviewerCard />
    </main>
  );
}
