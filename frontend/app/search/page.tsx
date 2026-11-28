"use client";

import { AdvancedSearch } from "@/components/search/AdvancedSearch";
import { useRouter, useSearchParams } from "next/navigation";
import { toast } from "@/components/ui/sonner";
import { useEffect, useState, Suspense } from "react";
import { QueuePageShell } from "@/components/shared/QueuePageShell";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { FileText, Mail, Briefcase, Layers, Info } from "lucide-react";
import { ErrorBoundary } from "@/components/shared/ErrorBoundary";
import { buildSearchHighlightParams } from "@/lib/search-highlight";
import { describeSearchScope } from "@/lib/search-scope";
import { useSearchScope } from "@/hooks/use-search-scope";

type SearchContext = "all" | "documents" | "correspondence" | "cases";

function SearchForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [context, setContext] = useState<SearchContext>("all");
  const searchScope = useSearchScope();
  const scopeNote = describeSearchScope(searchScope);

  useEffect(() => {
    const urlContext = searchParams.get("context");
    if (urlContext && ["all", "documents", "correspondence", "cases"].includes(urlContext)) {
      setContext(urlContext as SearchContext);
    }
  }, [searchParams]);

  const handleContextChange = (value: string) => {
    const next = value as SearchContext;
    setContext(next);
    const params = new URLSearchParams(searchParams.toString());
    if (next === "all") {
      params.delete("context");
    } else {
      params.set("context", next);
    }
    const qs = params.toString();
    router.push(qs ? `/search?${qs}` : "/search", { scroll: false });
  };

  return (
    <ErrorBoundary>
      <QueuePageShell
        title="Search"
        subtitle="Find the exact document, correspondence, or case you need using filters and full-text search."
      >
        {scopeNote ? (
          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{scopeNote}</span>
          </p>
        ) : null}
        <Tabs value={context} onValueChange={handleContextChange} className="w-full space-y-5">
          <TabsList>
            {/* Icons are a desktop affordance: without them all four scopes fit
                a 390px screen instead of scrolling out of view. */}
            <TabsTrigger value="all" className="flex items-center gap-2 [&_svg]:hidden sm:[&_svg]:block">
              <Layers className="h-4 w-4" />
              All
            </TabsTrigger>
            <TabsTrigger value="documents" className="flex items-center gap-2 [&_svg]:hidden sm:[&_svg]:block">
              <FileText className="h-4 w-4" />
              Documents
            </TabsTrigger>
            <TabsTrigger value="correspondence" className="flex items-center gap-2 [&_svg]:hidden sm:[&_svg]:block">
              <Mail className="h-4 w-4" />
              Correspondence
            </TabsTrigger>
            <TabsTrigger value="cases" className="flex items-center gap-2 [&_svg]:hidden sm:[&_svg]:block">
              <Briefcase className="h-4 w-4" />
              Cases
            </TabsTrigger>
          </TabsList>

          <TabsContent value={context} className="mt-0">
              <AdvancedSearch
              context={context}
              scope={searchScope}
              onResultSelect={(result, searchQuery) => {
                if (!result.id) return;

                const resultType =
                  result._type ||
                  (result.document_type ? "document" : result.case_type ? "case" : "correspondence");
                const isCorrespondence = resultType === "correspondence";
                const isCase = resultType === "case";
                const matchField = String(result._match_field ?? result.match_field ?? "");
                const qs = buildSearchHighlightParams(searchQuery, matchField);

                if (isCase) {
                  router.push(`/cases/${result.id}${qs}`);
                } else if (isCorrespondence) {
                  const corrId = result.correspondence_id || result.id;
                  if (corrId) {
                    router.push(`/correspondence/${corrId}${qs}`);
                  } else {
                    toast.error("Unable to navigate to correspondence item");
                  }
                } else {
                  router.push(`/dms/${result.id}${qs}`);
                }
              }}
            />
          </TabsContent>
        </Tabs>
      </QueuePageShell>
    </ErrorBoundary>
  );
}

export default function SearchPage() {
  return (
    <Suspense fallback={null}>
      <SearchForm />
    </Suspense>
  );
}
