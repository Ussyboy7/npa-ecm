import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TooltipProvider } from '@/components/ui/tooltip';
import { SealBadge, type SealData } from '../SealBadge';

const seal = (overrides: Partial<SealData> = {}): SealData => ({
  id: 'seal-1',
  serialNumber: 'NPA-20261111-0824CD92',
  verificationUrl: '/verify/NPA-20261111-0824CD92',
  sealedBy: 'ABUBAKAR MOHAMMED DANTSOHO',
  officeName: 'NIGERIAN PORTS AUTHORITY',
  officeTitle: 'Managing Director',
  sealedAt: '2026-11-11T17:52:00.000Z',
  isValid: true,
  ...overrides,
});

const renderBadge = (sealData: SealData) =>
  render(
    <TooltipProvider>
      <SealBadge sealData={sealData} />
    </TooltipProvider>,
  );

describe('SealBadge', () => {
  it('labels a valid seal as Sealed', () => {
    renderBadge(seal());

    expect(screen.getByText('Sealed')).toBeTruthy();
    expect(screen.queryByText('Revoked')).toBeNull();
  });

  it('labels a recalled seal as Revoked, never Sealed', () => {
    renderBadge(
      seal({
        isValid: false,
        invalidatedAt: '2026-11-26T16:46:00.000Z',
        invalidatedReason: 'Minute recalled by ABUBAKAR DANTSOHO',
      }),
    );

    expect(screen.getByText('Revoked')).toBeTruthy();
    expect(screen.queryByText('Sealed')).toBeNull();
  });
});
