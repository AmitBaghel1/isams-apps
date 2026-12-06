import { createClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

/** Deploy 1: the live site's sign-in. Null on localhost and in CI, where the demo role
 * switcher stands in for sign-in. The publishable key is safe in the browser: every table has
 * row-level security on and no policies, so only the API reaches the data. */
export const supabase = url && key ? createClient(url, key) : null;
