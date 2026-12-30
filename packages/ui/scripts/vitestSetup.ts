// Testing Library's own wait is a second, which a Linux CI runner meets and a slower machine does not:
// a test that mounts a whole viewer and waits for a lazily mounted 3D surface passes alone and times out
// under a full suite's load. Five seconds is still a hang guard — every wait here ends on the condition,
// never on a sleep — and a test that never settles still fails.
import { configure } from "@testing-library/react";

configure({ asyncUtilTimeout: 5000 });
