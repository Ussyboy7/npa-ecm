"use client";

import { FileX, Search, Inbox } from 'lucide-react';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

type EmptyStateIconName = 'file' | 'search' | 'inbox';

interface EmptyStateProps {
  icon?: EmptyStateIconName | React.ReactNode;
  title?: string;
  message?: string;
  actionLabel?: string;
  onAction?: () => void;
  variant?: 'default' | 'muted' | 'dashed';
  className?: string;
}

const iconMap = {
  file: FileX,
  search: Search,
  inbox: Inbox,
} satisfies Record<EmptyStateIconName, typeof FileX>;

export const EmptyState = ({
  icon = 'file',
  title = 'No items found',
  message = 'There are no items to display at this time.',
  actionLabel,
  onAction,
  variant = 'default',
  className,
}: EmptyStateProps) => {
  const isNamedIcon = typeof icon === 'string' && icon in iconMap;
  const IconComponent = isNamedIcon ? iconMap[icon as EmptyStateIconName] : null;
  const CustomIcon = isNamedIcon ? null : icon;

  const variantClasses = {
    default: 'border-border bg-card',
    muted: 'border-muted bg-muted/30',
    dashed: 'border-dashed bg-muted/20',
  };

  return (
    <Card className={cn('border', variantClasses[variant], className)}>
      <CardContent className="flex flex-col items-center justify-center gap-2.5 px-6 py-10">
        {IconComponent && (
          <IconComponent className="h-10 w-10 text-muted-foreground" />
        )}
        {CustomIcon && <div className="text-muted-foreground">{CustomIcon}</div>}
        
        <div className="text-center space-y-1">
          <h3 className="font-semibold text-sm">{title}</h3>
          <p className="text-sm text-muted-foreground max-w-sm">{message}</p>
        </div>

        {actionLabel && onAction && (
          <Button
            onClick={onAction}
            variant="outline"
            size="sm"
            className="mt-2"
          >
            {actionLabel}
          </Button>
        )}
      </CardContent>
    </Card>
  );
};
