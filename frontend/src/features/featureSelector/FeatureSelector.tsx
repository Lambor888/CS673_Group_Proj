// import { useParams } from 'react-router-dom'
// import { useCallback, useEffect, useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import './FeatureSelector.css'



export function FeatureSelector(){
    const lst: string[] = ["Roof Tops", "Vegetation", "People", "Street Markers", "Signs"]
    const navigator = useNavigate()
    return (

        <div className="selector-page">
            <p>Choose Feature to Practice</p>
            {Array.from(lst, (value, index) => {
                return(
                    <button className="button" onClick={() => navigator(`/featurePractice/${index}`)}>{value}</button>
                )
            })}
            
        </div>
    )


}
