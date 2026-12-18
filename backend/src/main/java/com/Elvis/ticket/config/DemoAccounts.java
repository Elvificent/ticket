package com.Elvis.ticket.config;

import java.util.Set;

/**
 * Shared public demo accounts. Guests may log in as any role to try the
 * demo platform, but must not lock other guests out or persist changes to
 * these accounts: password/email/role changes are blocked in UserService.
 */
public final class DemoAccounts {
    private DemoAccounts() {}

    public static final Set<String> EMAILS = Set.of(
            "admin@example.com",
            "ms@example.com", "m3@example.com", "mx@example.com",
            "my@example.com", "ct@example.com",
            "l1ms@example.com", "l1m3@example.com", "l1mx@example.com",
            "l1my@example.com", "l1ct@example.com",
            "l2ms@example.com", "l2m3@example.com", "l2mx@example.com",
            "l2my@example.com", "l2ct@example.com",
            "l3ms@example.com", "l3m3@example.com", "l3mx@example.com",
            "l3my@example.com", "l3ct@example.com",
            "svip@example.com", "vip@example.com", "cus@example.com");

    public static boolean isDemo(String email) {
        return email != null && EMAILS.contains(email.toLowerCase());
    }
}
