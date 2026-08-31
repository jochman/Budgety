'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { Mail } from 'lucide-react';
import { signIn } from 'next-auth/react';
import { useRouter } from 'next/navigation';
import * as React from 'react';
import { useForm } from 'react-hook-form';
import { toast } from 'sonner';
import { z } from 'zod';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Separator } from '@/components/ui/separator';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

const passwordSchema = z.object({
  email: z.string().email('Enter a valid email address.'),
  password: z.string().min(8, 'Passwords are at least 8 characters.'),
  name: z.string().max(200).optional(),
});

const linkSchema = z.object({
  email: z.string().email('Enter a valid email address.'),
});

type PasswordValues = z.infer<typeof passwordSchema>;
type LinkValues = z.infer<typeof linkSchema>;

interface SignInFormProps {
  callbackUrl: string;
  googleEnabled: boolean;
  initialError?: string | null;
}

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return <p className="text-xs text-destructive">{message}</p>;
}

export function SignInForm({ callbackUrl, googleEnabled, initialError }: SignInFormProps) {
  const router = useRouter();
  const [mode, setMode] = React.useState<'signin' | 'signup'>('signin');
  const [linkToken, setLinkToken] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (initialError) {
      toast.error('Sign-in failed', { description: 'Check your details and try again.' });
    }
  }, [initialError]);

  const passwordForm = useForm<PasswordValues>({
    resolver: zodResolver(passwordSchema),
    defaultValues: { email: '', password: '', name: '' },
  });

  const linkForm = useForm<LinkValues>({
    resolver: zodResolver(linkSchema),
    defaultValues: { email: '' },
  });

  const onPasswordSubmit = passwordForm.handleSubmit(async (values) => {
    if (mode === 'signup') {
      const response = await fetch('/api/register', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          email: values.email,
          password: values.password,
          name: values.name || undefined,
        }),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as
          | { error?: { message?: string } }
          | null;
        toast.error('Could not create the account', {
          description: body?.error?.message ?? 'Please try a different email address.',
        });
        return;
      }
    }

    const result = await signIn('credentials', {
      email: values.email,
      password: values.password,
      redirect: false,
    });

    if (result?.error) {
      toast.error('Invalid email or password');
      return;
    }
    router.push(callbackUrl);
    router.refresh();
  });

  const onLinkSubmit = linkForm.handleSubmit(async (values) => {
    const response = await fetch('/api/magic-link', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(values),
    });
    if (!response.ok) {
      toast.error('Could not send the sign-in link');
      return;
    }
    const body = (await response.json()) as { sent: boolean; token: string | null };
    setLinkToken(body.token);
    toast.success('Check your inbox', {
      description: body.token
        ? 'Development mode: use the button below to continue.'
        : 'We sent you a sign-in link.',
    });
  });

  const continueWithLinkToken = async () => {
    if (!linkToken) return;
    const result = await signIn('magic-link', { token: linkToken, redirect: false });
    if (result?.error) {
      toast.error('That sign-in link is no longer valid');
      return;
    }
    router.push(callbackUrl);
    router.refresh();
  };

  return (
    <div className="space-y-5">
      {googleEnabled ? (
        <>
          <Button
            variant="outline"
            className="w-full"
            onClick={() => void signIn('google', { callbackUrl })}
          >
            <svg viewBox="0 0 24 24" className="size-4" aria-hidden>
              <path
                fill="#4285F4"
                d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.7v3h3.9c2.3-2.1 3.5-5.2 3.5-8.9Z"
              />
              <path
                fill="#34A853"
                d="M12 24c3.2 0 5.9-1.1 7.9-2.9l-3.9-3c-1.1.7-2.5 1.2-4 1.2-3.1 0-5.7-2.1-6.6-4.9H1.4v3.1A12 12 0 0 0 12 24Z"
              />
              <path fill="#FBBC05" d="M5.4 14.4a7.2 7.2 0 0 1 0-4.6V6.7H1.4a12 12 0 0 0 0 10.8l4-3.1Z" />
              <path
                fill="#EA4335"
                d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.4 6.7l4 3.1C6.3 6.9 8.9 4.8 12 4.8Z"
              />
            </svg>
            Continue with Google
          </Button>
          <div className="flex items-center gap-3">
            <Separator className="flex-1" />
            <span className="text-xs uppercase tracking-wide text-muted-foreground">or</span>
            <Separator className="flex-1" />
          </div>
        </>
      ) : null}

      <Tabs defaultValue="password">
        <TabsList className="grid w-full grid-cols-2">
          <TabsTrigger value="password">Password</TabsTrigger>
          <TabsTrigger value="link">Sign-in link</TabsTrigger>
        </TabsList>

        <TabsContent value="password">
          <form onSubmit={onPasswordSubmit} className="space-y-4" noValidate>
            {mode === 'signup' ? (
              <div className="space-y-1.5">
                <Label htmlFor="name">Name</Label>
                <Input id="name" autoComplete="name" {...passwordForm.register('name')} />
              </div>
            ) : null}

            <div className="space-y-1.5">
              <Label htmlFor="email">Work email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                placeholder="you@company.com"
                {...passwordForm.register('email')}
              />
              <FieldError message={passwordForm.formState.errors.email?.message} />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                {...passwordForm.register('password')}
              />
              <FieldError message={passwordForm.formState.errors.password?.message} />
            </div>

            <Button type="submit" className="w-full" loading={passwordForm.formState.isSubmitting}>
              {mode === 'signup' ? 'Create account' : 'Sign in'}
            </Button>

            <p className="text-center text-xs text-muted-foreground">
              {mode === 'signup' ? 'Already have an account?' : 'No account yet?'}{' '}
              <button
                type="button"
                className="font-medium text-primary underline-offset-4 hover:underline"
                onClick={() => setMode(mode === 'signup' ? 'signin' : 'signup')}
              >
                {mode === 'signup' ? 'Sign in' : 'Create one'}
              </button>
            </p>
          </form>
        </TabsContent>

        <TabsContent value="link">
          <form onSubmit={onLinkSubmit} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <Label htmlFor="link-email">Work email</Label>
              <Input
                id="link-email"
                type="email"
                autoComplete="email"
                placeholder="you@company.com"
                {...linkForm.register('email')}
              />
              <FieldError message={linkForm.formState.errors.email?.message} />
            </div>
            <Button type="submit" variant="outline" className="w-full" loading={linkForm.formState.isSubmitting}>
              <Mail /> Email me a sign-in link
            </Button>
            {linkToken ? (
              <Button type="button" className="w-full" onClick={() => void continueWithLinkToken()}>
                Continue with the development link
              </Button>
            ) : null}
          </form>
        </TabsContent>
      </Tabs>
    </div>
  );
}
