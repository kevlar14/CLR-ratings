// Run privately. Only the digest is stored as part of the property name.
const {createHash, randomBytes} = require("node:crypto");
const code = randomBytes(32).toString("hex");
const digest = createHash("sha256").update(code).digest("hex");
console.log("Property name", "invite_" + digest);
console.log("Property value", JSON.stringify({role: "organizer"}));
console.log("Private link", "https://kevlar14.github.io/CLR-ratings/#organizer=" + code);
