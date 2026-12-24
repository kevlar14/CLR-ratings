// Run privately. Only the digest is stored as part of the property name.
const {createHash, randomBytes} = require("node:crypto");
const [, , role, player] = process.argv;
if (!["member", "organizer"].includes(role) || (role === "member" && !player)) {
  console.error('Usage: node tools/create-invite.cjs member "Roster name" | organizer');
  process.exit(1);
}
const code = randomBytes(32).toString("hex");
const digest = createHash("sha256").update(code).digest("hex");
console.log("Property name", "invite_" + digest);
console.log("Property value", JSON.stringify({id: randomBytes(6).toString("hex"), role, player}));
console.log("Private invite code", code);
