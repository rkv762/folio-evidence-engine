import { redirect } from "next/navigation";

// Signed-in users land on Operations by default; middleware.ts sends anyone else to /login first.
export default function Home() {
  redirect("/operations");
}
