import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ConfirmDialog } from "../confirm-dialog";

const renderConfirm = (props: Partial<React.ComponentProps<typeof ConfirmDialog>> = {}) => {
  const onConfirm = vi.fn();
  const onOpenChange = vi.fn();
  render(
    <ConfirmDialog
      open
      onOpenChange={onOpenChange}
      title="Delete users?"
      description="Permanently delete 3 selected users?"
      confirmLabel="Delete permanently"
      onConfirm={onConfirm}
      {...props}
    />,
  );
  return { onConfirm, onOpenChange };
};

describe("ConfirmDialog", () => {
  it("asks the question and names the consequence", () => {
    renderConfirm();
    expect(screen.getByRole("alertdialog")).toBeTruthy();
    expect(screen.getByText("Delete users?")).toBeTruthy();
    expect(screen.getByText("Permanently delete 3 selected users?")).toBeTruthy();
  });

  it("cancels first and confirms on the action", () => {
    const { onConfirm } = renderConfirm();
    const buttons = screen.getAllByRole("button").map((button) => button.textContent?.trim());
    expect(buttons).toEqual(["Cancel", "Delete permanently"]);

    const footer = screen.getByRole("button", { name: "Cancel" }).parentElement;
    expect(footer?.className).toContain("flex-col");
    expect(footer?.className).not.toContain("flex-col-reverse");

    fireEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("paints a destructive action destructively and shows the warning glyph", () => {
    renderConfirm({ tone: "destructive" });
    const confirm = screen.getByRole("button", { name: "Delete permanently" });
    expect(confirm.className).toContain("bg-destructive");
    expect(confirm.className).not.toContain("bg-primary");

    const title = screen.getByText("Delete users?").parentElement;
    expect(title?.querySelector("svg")).not.toBeNull();
  });

  it("keeps a neutral action neutral", () => {
    renderConfirm({ tone: "default", confirmLabel: "Archive" });
    const confirm = screen.getByRole("button", { name: "Archive" });
    expect(confirm.className).toContain("bg-primary");
    expect(confirm.className).not.toContain("bg-destructive");
  });

  it("keeps the confirm blocked until required detail is provided", () => {
    const { onConfirm } = renderConfirm({ confirmDisabled: true });
    const confirm = screen.getByRole("button", { name: "Delete permanently" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);

    fireEvent.click(confirm);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("stays open after confirming when the caller owns closing", () => {
    const onOpenChange = vi.fn();
    const onConfirm = vi.fn();
    render(
      <ConfirmDialog
        open
        onOpenChange={onOpenChange}
        title="Complete this correspondence?"
        description="It leaves the active queue and is filed as complete."
        confirmLabel="Complete"
        preventClose
        onConfirm={onConfirm}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Complete" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
  });

  it("blocks both actions while the work is running", () => {
    const { onConfirm } = renderConfirm({ loading: true, busyLabel: "Deleting…" });

    const busy = screen.getByRole("button", { name: /Deleting/ }) as HTMLButtonElement;
    expect(busy.disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement).disabled).toBe(true);
    expect(busy.querySelector("svg")).not.toBeNull();

    fireEvent.click(busy);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
