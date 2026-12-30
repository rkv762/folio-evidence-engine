import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";

/**
 * Server-side Supabase client (Server Components, Route Handlers, middleware) — reads the
 * session from cookies, never from a token passed by the browser. Uses the anon key: RLS on
 * Supabase's side is what scopes access, not this client (plan.md's "server routes are the only
 * code that touches Pinecone/Supabase service credentials" applies to the service-role client
 * below, not this one).
 */
export async function createClient() {
  const cookieStore = await cookies();

  return createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll() {
          return cookieStore.getAll();
        },
        setAll(cookiesToSet) {
          try {
            for (const { name, value, options } of cookiesToSet) {
              cookieStore.set(name, value, options);
            }
          } catch {
            // Called from a Server Component with no response to attach cookies to — fine as
            // long as middleware.ts is also refreshing the session (it is).
          }
        },
      },
    },
  );
}
