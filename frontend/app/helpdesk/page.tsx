"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import { appType } from "@/lib/app-type";
import { createSupportTicket } from "@/lib/support-api";

export default function HelpdeskPage() {
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState<"low" | "medium" | "high">("medium");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event?: React.FormEvent<HTMLFormElement>) => {
    event?.preventDefault();
    if (!subject.trim() || !description.trim()) {
      toast.error("Subject and description are required");
      return;
    }
    setSubmitting(true);
    try {
      await createSupportTicket({ subject: subject.trim(), description: description.trim(), priority });
      toast.success("Support ticket submitted");
      setSubject("");
      setDescription("");
    } catch {
      toast.error("Failed to submit ticket");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="container mx-auto px-4 py-4 md:px-6 md:py-5">
      <div className="mx-auto w-full max-w-3xl space-y-4">
        <div>
          <h1 className={appType.pageTitleList}>Get support</h1>
          <p className={appType.pageSubtitle}>
            Report an ECM problem. Tier 1 replies within 4 business hours.
          </p>
        </div>

        <form
          onSubmit={handleSubmit}
          className="overflow-hidden rounded-2xl border border-border bg-background"
        >
          <div className="space-y-4 p-4 sm:p-5">
            <div className="space-y-1.5">
              <Label htmlFor="ticket-subject" className="text-[13px]">
                Subject
              </Label>
              <Input
                id="ticket-subject"
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
                placeholder="e.g. A document in my inbox will not open"
                className="h-9"
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ticket-priority" className="text-[13px]">
                Priority
              </Label>
              <Select
                value={priority}
                onValueChange={(value: "low" | "medium" | "high") => setPriority(value)}
              >
                <SelectTrigger id="ticket-priority" className="h-9">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="low">Low</SelectItem>
                  <SelectItem value="medium">Medium</SelectItem>
                  <SelectItem value="high">High</SelectItem>
                </SelectContent>
              </Select>
              <p className={appType.caption}>High means work is blocked for your office.</p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ticket-description" className="text-[13px]">
                Description
              </Label>
              <Textarea
                id="ticket-description"
                rows={6}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="What you were doing, what happened, and what you expected instead."
                className="resize-y"
                required
              />
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 border-t border-border/60 px-4 py-3 sm:px-5">
            <p className={cn(appType.caption, "hidden sm:block")}>
              We reply to the email on your account.
            </p>
            <Button type="submit" size="compact" disabled={submitting} className="ml-auto">
              {submitting ? "Submitting…" : "Submit ticket"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
