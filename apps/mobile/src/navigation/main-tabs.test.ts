import { describe, expect, it } from 'vitest';

import { mainTabCopy, mainTabs, selectedMainTabName } from './main-tabs';

describe('main tab contract', () => {
  it('keeps four stable and unambiguous route-group targets', () => {
    expect(mainTabs).toHaveLength(4);
    expect(new Set(mainTabs.map((tab) => tab.name)).size).toBe(mainTabs.length);
    expect(new Set(mainTabs.map((tab) => tab.href)).size).toBe(mainTabs.length);
    expect(mainTabs.map((tab) => tab.href)).toEqual([
      '/(tabs)/(home)',
      '/(tabs)/(nearby)',
      '/(tabs)/(report)',
      '/(tabs)/(reliability)',
    ]);
  });

  it('provides reviewed Hebrew visible and accessibility copy', () => {
    for (const tab of mainTabs) {
      expect(tab.label).toMatch(/[א-ת]/);
      expect(tab.accessibilityLabel).toMatch(/[א-ת]/);
      expect(tab.accessibilityLabel.length).toBeGreaterThan(tab.label.length);
    }
  });

  it('derives the selected tab from Expo route groups rather than the shared web pathname', () => {
    expect(selectedMainTabName(['(tabs)', '(report)'])).toBe(mainTabCopy.report.name);
    expect(selectedMainTabName(['(tabs)', '(reliability)'])).toBe(mainTabCopy.reliability.name);
    expect(selectedMainTabName([])).toBe(mainTabCopy.home.name);
  });
});
