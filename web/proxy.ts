import { type NextRequest } from "next/server";
import { updateSession } from "@/lib/supabase/middleware";

// FR-036: Operations/Research/Review/Engineering all require a signed-in Supabase session.
export async function proxy(request: NextRequest) {
  return await updateSession(request);
}

export const config = {
  matcher: [
    /*
     * Match every request path except:
     * - _next/static, _next/image (Next.js internals)
     * - favicon.ico
     * - image files
     */
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)",
  ],
};
