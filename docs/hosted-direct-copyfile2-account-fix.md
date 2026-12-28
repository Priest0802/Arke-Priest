# Direct CopyFile2 contract — narrow account-parameter correction

Source only: exact failed remote parent
57570cbf6f743fb3ddf7c98bdcca0f6f97e1fbae, run 52326858342. The fixed
result was STOPPED / PARENT_ACCOUNT with child null. The original
account description was 53 characters; the documented New-LocalUser
Description maximum is 48:
https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.localaccounts/new-localuser?view=powershell-7.6#-description

The prior working supervisor used a 42-character description. This is
a concrete documented source parameter defect, not a claim that the
suppressed actual runtime exception was definitively that error.

Use 32-character fixed description "Disposable direct CopyFile2 test";
pure preflight checks exact synthetic name form and <=20 length, and
description 1..48 length. Seven new pure policy cases include exact
literal, 48/49 and 20/21 boundaries and missing/invalid shape. Fixed
public stage markers distinguish PARENT_ACCOUNT_PARAMETERS,
PARENT_ACCOUNT_COLLISION, PARENT_ACCOUNT_CREDENTIAL, PARENT_ACCOUNT_CREATE, and
PARENT_ACCOUNT_GROUP_CHECK, with no raw errors, names, SIDs, passwords,
or environment values. No security, privilege, identity, containment,
ACL, process-tree, timeout, cleanup, report schema, direct code, or
actual native arm change. The reviewed V2 three-file source hash remains
identical.

New distinct creation-only branch selector
`athena/direct-copyfile2-contract-account-fix` with its own workflow
verifies exact failed remote parent plus original reviewed source digest
and all updated script hashes. The original failed branch and workflow
remain immutable. One potential standard public Windows hosted initial
push attempt only, no manual dispatch/rerun, no artifacts or fees;
separate approval required. No workflow/native run or account creation
in preparing this source.
