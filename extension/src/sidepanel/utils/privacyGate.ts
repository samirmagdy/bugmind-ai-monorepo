/**
 * Applies capability privacy settings before AI payloads leave the browser.
 */
import { redactForAi, redactObjectForAi } from './piiRedaction';
import type { IssueContextPayload, JiraCapabilityPrivacySettings } from '../types';

const DEFAULT_PRIVACY: JiraCapabilityPrivacySettings = {
  fieldsSentToAi: [],
  excludedFieldsFromAi: [],
  maskSensitiveData: true,
  disableCommentsExtraction: false,
  disableAttachmentMetadataExtraction: false,
  externalAiDisabled: false,
  minimalDataAiMode: false,
  domainAllowlist: [],
  projectAllowlist: [],
};

export function resolvePrivacySettings(
  privacy?: Partial<JiraCapabilityPrivacySettings> | null,
): JiraCapabilityPrivacySettings {
  return { ...DEFAULT_PRIVACY, ...(privacy || {}) };
}

export function assertAiAllowed(privacy?: Partial<JiraCapabilityPrivacySettings> | null): void {
  const settings = resolvePrivacySettings(privacy);
  if (settings.externalAiDisabled) {
    throw new Error('External AI is disabled in privacy settings. Enable it in Settings to continue.');
  }
}

export function sanitizeTextForAi(
  text: string,
  privacy?: Partial<JiraCapabilityPrivacySettings> | null,
): string {
  const settings = resolvePrivacySettings(privacy);
  if (!text) return text;
  if (settings.minimalDataAiMode) {
    // Keep short preview only in minimal mode.
    const truncated = text.length > 500 ? `${text.slice(0, 500)}\n... (minimal AI mode truncation) ...` : text;
    return settings.maskSensitiveData ? redactForAi(truncated) : truncated;
  }
  return settings.maskSensitiveData ? redactForAi(text) : text;
}

export function sanitizeIssueContextForAi(
  context: IssueContextPayload,
  privacy?: Partial<JiraCapabilityPrivacySettings> | null,
): IssueContextPayload {
  const settings = resolvePrivacySettings(privacy);
  const next: IssueContextPayload = {
    issue_key: context.issue_key,
    summary: sanitizeTextForAi(context.summary || '', settings),
    description: sanitizeTextForAi(context.description || '', settings),
    acceptance_criteria: sanitizeTextForAi(context.acceptance_criteria || '', settings),
  };

  if (settings.excludedFieldsFromAi?.length) {
    const excluded = new Set(settings.excludedFieldsFromAi.map((f) => f.toLowerCase()));
    if (excluded.has('description')) next.description = '';
    if (excluded.has('acceptance_criteria') || excluded.has('acceptancecriteria')) {
      next.acceptance_criteria = '';
    }
    if (excluded.has('summary')) next.summary = next.issue_key || '';
  }

  if (settings.fieldsSentToAi?.length) {
    const allowed = new Set(settings.fieldsSentToAi.map((f) => f.toLowerCase()));
    if (!allowed.has('description')) next.description = '';
    if (!allowed.has('acceptance_criteria') && !allowed.has('acceptancecriteria')) {
      next.acceptance_criteria = '';
    }
    if (!allowed.has('summary')) next.summary = next.issue_key || '';
  }

  return next;
}

export function sanitizeObjectForAi<T extends Record<string, unknown>>(
  obj: T,
  privacy?: Partial<JiraCapabilityPrivacySettings> | null,
): T {
  const settings = resolvePrivacySettings(privacy);
  if (!settings.maskSensitiveData) return obj;
  return redactObjectForAi(obj);
}
