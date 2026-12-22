"use server";

import { requireAdmin } from "@/lib/auth";
import type { ActionState } from "@/lib/action-state";
import * as operations from "@/lib/dashboard-operations";

export async function addSourceAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.addSourceAction(await requireAdmin(), _prev, formData);
}

export async function toggleSourceAction(formData: FormData): Promise<void> {
  return operations.toggleSourceAction(await requireAdmin(), formData);
}

export async function deleteSourceAction(formData: FormData): Promise<void> {
  return operations.deleteSourceAction(await requireAdmin(), formData);
}

export async function pollSourceAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.pollSourceAction(await requireAdmin(), _prev, formData);
}

export async function queueImportAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.queueImportAction(await requireAdmin(), _prev, formData);
}

export async function enqueueJobAction(formData: FormData): Promise<void> {
  return operations.enqueueJobAction(await requireAdmin(), formData);
}

export async function approveContentAction(formData: FormData): Promise<void> {
  return operations.approveContentAction(await requireAdmin(), formData);
}

export async function finalizeManualUploadAction(formData: FormData): Promise<void> {
  return operations.finalizeManualUploadAction(await requireAdmin(), formData);
}

export async function rejectScriptAction(formData: FormData): Promise<void> {
  return operations.rejectScriptAction(await requireAdmin(), formData);
}

export async function regenerateStoryboardAction(formData: FormData): Promise<void> {
  return operations.regenerateStoryboardAction(await requireAdmin(), formData);
}

export async function regenerateVideoAction(formData: FormData): Promise<void> {
  return operations.regenerateVideoAction(await requireAdmin(), formData);
}

export async function retryJobAction(formData: FormData): Promise<void> {
  return operations.retryJobAction(await requireAdmin(), formData);
}

export async function cancelJobAction(formData: FormData): Promise<void> {
  return operations.cancelJobAction(await requireAdmin(), formData);
}

export async function toggleKillSwitchAction(formData: FormData): Promise<void> {
  return operations.toggleKillSwitchAction(await requireAdmin(), formData);
}

export async function saveQuotaAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.saveQuotaAction(await requireAdmin(), _prev, formData);
}

export async function saveAiSettingsAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.saveAiSettingsAction(await requireAdmin(), _prev, formData);
}

export async function saveAutomationSettingsAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.saveAutomationSettingsAction(await requireAdmin(), _prev, formData);
}

export async function saveVideoSettingsAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return operations.saveVideoSettingsAction(await requireAdmin(), _prev, formData);
}

export async function deleteVideoFileAction(formData: FormData): Promise<void> {
  return operations.deleteVideoFileAction(await requireAdmin(), formData);
}
