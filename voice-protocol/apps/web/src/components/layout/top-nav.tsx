'use client';

import type { Workspace } from '@voice-protocol/shared-types';
import { Building2, LogOut, Settings } from 'lucide-react';
import { signOut } from 'next-auth/react';
import Link from 'next/link';

import { Logo } from '@/components/layout/logo';
import { ThemeToggle } from '@/components/layout/theme-toggle';
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { initials } from '@/lib/format';

interface TopNavProps {
  user: { name?: string | null; email?: string | null; image?: string | null };
  workspaces: Workspace[];
}

export function TopNav({ user, workspaces }: TopNavProps) {
  const displayName = user.name || user.email || 'Account';
  const workspace = workspaces[0];

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
      <div className="flex h-14 items-center gap-4 px-4 sm:px-6">
        <Link href="/meetings" className="focus-ring rounded-md">
          <Logo />
        </Link>

        {workspace ? (
          <span className="hidden items-center gap-1.5 rounded-md border border-border px-2.5 py-1 text-xs text-muted-foreground sm:flex">
            <Building2 className="size-3.5" aria-hidden />
            {workspace.name}
          </span>
        ) : null}

        <div className="ml-auto flex items-center gap-1">
          <ThemeToggle />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Account menu">
                <Avatar className="size-7">
                  {user.image ? <AvatarImage src={user.image} alt="" /> : null}
                  <AvatarFallback>{initials(displayName)}</AvatarFallback>
                </Avatar>
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-60">
              <DropdownMenuLabel className="normal-case">
                <span className="block truncate text-sm font-medium text-foreground">
                  {displayName}
                </span>
                {user.email ? (
                  <span className="block truncate text-xs font-normal text-muted-foreground">
                    {user.email}
                  </span>
                ) : null}
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              {workspace ? (
                <DropdownMenuItem asChild>
                  <Link href={`/settings/${workspace.id}`}>
                    <Settings /> Workspace settings
                  </Link>
                </DropdownMenuItem>
              ) : null}
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => void signOut({ callbackUrl: '/' })}>
                <LogOut /> Sign out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    </header>
  );
}
