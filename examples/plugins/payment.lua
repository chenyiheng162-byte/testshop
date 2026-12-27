-- Copy this file to plugins/ next to neroshop.conf.
-- Change "Payment received" to "Deposit confirmed" below and restart neroshop.
-- With a synced remote node, for a confirmed 1.2 XMR payment you'll see "Deposit confirmed: 1.200000000000 XMR".
function onOutputReceived(amount, status, text)
    if status == "confirmed" then
        return "Payment received: " .. amount .. " XMR"
    end
end
