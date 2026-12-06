import { Badge } from "@/components/ui/badge"
import { PRIORITY_STYLE, type Priority } from "@/data/incidents"
import { cn } from "@/lib/utils"

export function PriorityBadge({
  priority,
  className,
}: {
  priority: Priority
  className?: string
}) {
  return (
    <Badge className={cn("font-bold", PRIORITY_STYLE[priority].className, className)}>
      {priority}
    </Badge>
  )
}
