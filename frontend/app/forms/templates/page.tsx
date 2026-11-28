"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { FileCheck, Loader2, Plus, Search, Eye } from "lucide-react";
import { getFormTemplates, type FormTemplate } from "@/lib/api/forms";
import { CreateFormDocumentDialog } from "@/components/dms/CreateFormDocumentDialog";
import { StatStrip } from "@/components/shared/StatStrip";
import { QueuePageShell } from "@/components/shared/QueuePageShell";
import { ListRowCard } from "@/components/shared/ListRowCard";
import { EmptyState } from "@/components/shared/EmptyState";
import { appType } from "@/lib/app-type";
import { cn } from "@/lib/utils";
import { logError } from "@/lib/client-logger";

const FormsTemplatesPage = () => {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [templates, setTemplates] = useState<FormTemplate[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [previewTemplate, setPreviewTemplate] = useState<FormTemplate | null>(null);
  const [selectedTemplate, setSelectedTemplate] = useState<FormTemplate | null>(null);
  const [createDialogOpen, setCreateDialogOpen] = useState(false);

  useEffect(() => {
    const loadTemplates = async () => {
      try {
        setLoading(true);
        const data = await getFormTemplates({ is_active: true });
        setTemplates(Array.isArray(data) ? data : []);
      } catch (error: unknown) {
        logError("Failed to load form templates", error);
        setTemplates([]);
      } finally {
        setLoading(false);
      }
    };
    void loadTemplates();
  }, []);

  const categories = useMemo(() => {
    const cats = new Set(templates.map((template) => template.category).filter(Boolean));
    return Array.from(cats);
  }, [templates]);

  const visibleTemplates = useMemo(() => {
    const search = searchQuery.trim().toLowerCase();
    return templates.filter((template) => {
      if (categoryFilter !== "all" && template.category !== categoryFilter) return false;
      if (!search) return true;
      return (
        template.name.toLowerCase().includes(search) ||
        (template.description || "").toLowerCase().includes(search) ||
        template.category.toLowerCase().includes(search)
      );
    });
  }, [templates, searchQuery, categoryFilter]);

  const getTemplateMetrics = (template: FormTemplate) => {
    const fields = template.structure?.fields || [];
    const required = fields.filter((field) => Boolean(field.required)).length;
    return {
      total: fields.length,
      required,
      sections: template.structure?.sections?.length || 0,
    };
  };

  const getSectionFields = (template: FormTemplate, sectionFieldIds: string[]) => {
    const fields = template.structure?.fields || [];
    const byIdOrName = new Map(fields.map((field) => [field.id, field] as const));
    fields.forEach((field) => byIdOrName.set(field.name, field));
    return sectionFieldIds
      .map((fieldId) => byIdOrName.get(fieldId))
      .filter((field): field is NonNullable<typeof field> => Boolean(field));
  };

  const isGenericSectionTitle = (template: FormTemplate, title?: string) => {
    if (!title) return true;
    const normalized = title.trim().toLowerCase();
    const templateName = template.name.trim().toLowerCase();
    return normalized === "main" || normalized === templateName;
  };

  const handleStartFromTemplate = (template: FormTemplate) => {
    setSelectedTemplate(template);
    setCreateDialogOpen(true);
  };

  const categoryOptions = [
    { value: "all", label: "All" },
    ...categories.map((category) => ({ value: category, label: category })),
  ];

  return (
    <>
      <QueuePageShell
        title="Form templates"
        subtitle="Organization-wide forms you can start from."
        actions={
          <Button variant="outline" size="compact" onClick={() => router.push("/dms")}>
            Back to documents
          </Button>
        }
        stats={
          <StatStrip
            items={[
              { key: "total", label: "Templates", value: templates.length },
              { key: "categories", label: "Categories", value: categories.length },
            ]}
          />
        }
      >
        <div className="rounded-xl bg-muted/30 p-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] max-w-sm flex-1">
              <Search
                className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                placeholder="Search templates"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                className="h-8 pl-8 text-xs"
                aria-label="Search form templates"
              />
            </div>
            {categories.length > 0 ? (
              <SegmentedControl
                value={categoryFilter}
                onValueChange={(value) => setCategoryFilter(value)}
                options={categoryOptions.map((option) => ({
                  ...option,
                  label: option.label.charAt(0).toUpperCase() + option.label.slice(1),
                }))}
                ariaLabel="Filter templates by category"
                tone="quiet"
                size="sm"
                className="sm:ml-auto sm:w-auto"
              />
            ) : null}
          </div>
        </div>

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading templates…
          </div>
        ) : visibleTemplates.length === 0 ? (
          <EmptyState
            icon="file"
            title="No templates found"
            message="No templates match this search or category. Clear the filters to see every template."
            variant="muted"
          />
        ) : (
          <div className="space-y-2">
            {visibleTemplates.map((template) => {
              const metrics = getTemplateMetrics(template);
              return (
                <ListRowCard
                  key={template.id}
                  density="compact"
                  onRowClick={() => handleStartFromTemplate(template)}
                  leading={
                    <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-muted/50">
                      <FileCheck className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                    </span>
                  }
                  actions={
                    <>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        aria-label={`Preview ${template.name}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          setPreviewTemplate(template);
                        }}
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        aria-label={`Start a form from ${template.name}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          handleStartFromTemplate(template);
                        }}
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </Button>
                    </>
                  }
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <p className={cn(appType.itemTitle, "truncate")}>{template.name}</p>
                    <Badge variant="secondary" className="h-5 px-1.5 text-[10px] capitalize">
                      {template.category}
                    </Badge>
                  </div>
                  {template.description ? (
                    <p className={cn(appType.meta, "mt-0.5 line-clamp-2")}>{template.description}</p>
                  ) : null}
                  <div className={cn(appType.caption, "mt-1 flex flex-wrap items-center gap-1.5")}>
                    <span>{metrics.required} required</span>
                    <span aria-hidden="true">·</span>
                    <span>{metrics.total} fields</span>
                    <span aria-hidden="true">·</span>
                    <span>
                      {metrics.sections} section{metrics.sections === 1 ? "" : "s"}
                    </span>
                  </div>
                </ListRowCard>
              );
            })}
          </div>
        )}
      </QueuePageShell>

      <Dialog open={!!previewTemplate} onOpenChange={(open) => !open && setPreviewTemplate(null)}>
        <DialogContent size="lg">
          <DialogHeader>
            <DialogTitle>{previewTemplate?.name}</DialogTitle>
            <DialogDescription>
              {previewTemplate?.description || "No template description provided."}
            </DialogDescription>
          </DialogHeader>
          {previewTemplate && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm">
                <Badge variant="secondary" className="capitalize">
                  {previewTemplate.category}
                </Badge>
                <span className="text-muted-foreground">
                  {getTemplateMetrics(previewTemplate).required} required ·{" "}
                  {getTemplateMetrics(previewTemplate).total} fields
                  {getTemplateMetrics(previewTemplate).sections > 1 && (
                    <> · {getTemplateMetrics(previewTemplate).sections} sections</>
                  )}
                </span>
              </div>
              {(previewTemplate.structure?.sections || []).length > 0 ? (
                <div className="max-h-[340px] space-y-2 overflow-y-auto pr-1">
                  {previewTemplate.structure.sections?.map((section) => (
                    <div key={section.id} className="space-y-2 rounded-xl bg-muted/30 p-3">
                      {!isGenericSectionTitle(previewTemplate, section.title) && (
                        <p className={appType.panelTitle}>{section.title}</p>
                      )}
                      <div className="space-y-1.5">
                        {getSectionFields(previewTemplate, section.fields)
                          .slice(0, 5)
                          .map((field) => (
                            <div
                              key={field.id}
                              className="flex items-center justify-between gap-2 rounded-lg border border-border/60 bg-background p-2"
                            >
                              <div className="min-w-0">
                                <p className="truncate text-[13px]">{field.label}</p>
                                <p className={cn(appType.caption, "capitalize")}>{field.type}</p>
                              </div>
                              {field.required && (
                                <Badge variant="outline" className="text-[10px]">
                                  Required
                                </Badge>
                              )}
                            </div>
                          ))}
                        {getSectionFields(previewTemplate, section.fields).length > 5 && (
                          <p className={appType.caption}>
                            +{getSectionFields(previewTemplate, section.fields).length - 5} more field
                            {getSectionFields(previewTemplate, section.fields).length - 5 === 1 ? "" : "s"}
                          </p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="max-h-[340px] space-y-1.5 overflow-y-auto pr-1">
                  {(previewTemplate.structure?.fields || []).map((field) => (
                    <div
                      key={field.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-border/60 p-2"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-[13px]">{field.label}</p>
                        <p className={cn(appType.caption, "capitalize")}>{field.type}</p>
                      </div>
                      {field.required && (
                        <Badge variant="outline" className="text-[10px]">
                          Required
                        </Badge>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" size="compact" onClick={() => setPreviewTemplate(null)}>
              Cancel
            </Button>
            {previewTemplate && (
              <Button
                size="compact"
                onClick={() => {
                  const selected = previewTemplate;
                  setPreviewTemplate(null);
                  handleStartFromTemplate(selected);
                }}
              >
                <Plus className="h-3.5 w-3.5" />
                Start form
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <CreateFormDocumentDialog
        open={createDialogOpen}
        onOpenChange={setCreateDialogOpen}
        onComplete={(documentId) => router.push(`/forms/${documentId}`)}
        initialTemplate={selectedTemplate}
      />
    </>
  );
};

export default FormsTemplatesPage;
